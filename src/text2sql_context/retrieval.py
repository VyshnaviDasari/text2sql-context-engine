from collections import deque
import re
from dataclasses import dataclass
from itertools import combinations

from text2sql_context.db import connect_db
from text2sql_context.ollama_client import select_schema_items
from text2sql_context.schema import (
    ForeignKeyMetadata,
    SchemaMetadata,
    TableMetadata,
    load_schema,
)
from text2sql_context.sql_generation import generate_sql_draft


@dataclass(frozen=True)
class RetrievedContext:
    # Schema metadata selected as relevant to one natural-language question.

    tables: tuple[TableMetadata, ...]
    relationships: tuple[ForeignKeyMetadata, ...]
    selected_columns: tuple[str, ...] = ()


def _tokens(text: str) -> set[str]:
    # Lowercase text and split it into word-like pieces.
    # For example, "Customer Region" becomes {"customer", "region"}.
    # This first version matches literal words; it does not understand synonyms.
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def retrieve_context(question: str, schema: SchemaMetadata) -> RetrievedContext:
    # Select tables when question words appear in their names, descriptions,
    # or columns. Include direct foreign keys only when both tables are selected.
    # This selects context only; it does not generate or run SQL.
    question_tokens = _tokens(question)
    if not question_tokens:
        return RetrievedContext(tables=(), relationships=())

    selected_table_names = []
    selected_column_names = []
    for table in schema.tables:
        table_tokens = _tokens(table.name + " " + table.description)
        if question_tokens & table_tokens:
            selected_table_names.append(table.name)

        for column in table.columns:
            column_tokens = _tokens(column.name + " " + column.description)
            if question_tokens & column_tokens:
                selected_column_names.append(f"{table.name}.{column.name}")

    return retrieve_context_from_selection(
        schema,
        selected_table_names,
        selected_column_names,
    )


def retrieve_context_from_selection(
    schema: SchemaMetadata,
    selected_table_names: tuple[str, ...] | list[str] | set[str],
    selected_column_names: tuple[str, ...] | list[str] | set[str],
) -> RetrievedContext:
    # Validate selected names before using them to build context.
    tables_by_name = {table.name: table for table in schema.tables}
    unknown_tables = set(selected_table_names) - tables_by_name.keys()
    if unknown_tables:
        raise ValueError(f"Unknown selected tables: {sorted(unknown_tables)}")

    columns_by_name = {
        f"{table.name}.{column.name}": table.name
        for table in schema.tables
        for column in table.columns
    }
    unknown_columns = set(selected_column_names) - columns_by_name.keys()
    if unknown_columns:
        raise ValueError(f"Unknown selected columns: {sorted(unknown_columns)}")

    selected_names = set(selected_table_names)
    selected_names.update(columns_by_name[name] for name in selected_column_names)

    # Treat each table as a node in a graph, with each foreign key as a link.
    # This lets us find a path when two relevant tables are not directly joined.
    adjacency: dict[str, list[tuple[str, ForeignKeyMetadata]]] = {
        table.name: [] for table in schema.tables
    }
    for relationship in schema.relationships:
        adjacency[relationship.source_table].append(
            (relationship.target_table, relationship)
        )
        adjacency[relationship.target_table].append(
            (relationship.source_table, relationship)
        )

    tables_to_include = set(selected_names)
    relationships_to_include: set[ForeignKeyMetadata] = set()

    # For each pair of matched tables, use breadth-first search to find the
    # shortest available foreign-key path. Add any in-between tables to context.
    for start, destination in combinations(sorted(selected_names), 2):
        queue = deque([start])
        previous: dict[str, tuple[str, ForeignKeyMetadata] | None] = {start: None}

        while queue and destination not in previous:
            current = queue.popleft()
            for neighbor, relationship in adjacency[current]:
                if neighbor not in previous:
                    previous[neighbor] = (current, relationship)
                    queue.append(neighbor)

        if destination not in previous:
            continue

        current = destination
        while current != start:
            previous_step = previous[current]
            if previous_step is None:
                break
            parent, relationship = previous_step
            tables_to_include.add(current)
            tables_to_include.add(parent)
            relationships_to_include.add(relationship)
            current = parent

    # Keep the original database order for predictable, readable output.
    tables = tuple(table for table in schema.tables if table.name in tables_to_include)
    relationships = tuple(
        relationship
        for relationship in schema.relationships
        if relationship in relationships_to_include
    )
    return RetrievedContext(
        tables=tables,
        relationships=relationships,
        selected_columns=tuple(sorted(selected_column_names)),
    )


def main() -> None:
    # Ask one question, load metadata, and display the matching schema context.
    # This learning demo does not generate or execute SQL.
    question = input("Ask a question about the sample database: ").strip()
    if not question:
        print("Please enter a non-empty question.")
        return

    with connect_db() as connection:
        schema = load_schema(connection)
    selection = select_schema_items(question, schema)
    print(f"\nOllama selected tables: {', '.join(selection.tables) or '(none)'}")
    print(f"Ollama selected columns: {', '.join(selection.columns) or '(none)'}")
    context = retrieve_context_from_selection(
        schema,
        selection.tables,
        selection.columns,
    )

    if not context.tables:
        print("No matching tables found. Try using terms from the schema descriptions.")
        return

    # Show selected columns plus foreign-key columns needed to form the joins.
    join_columns = {
        f"{relationship.source_table}.{column}"
        for relationship in context.relationships
        for column in relationship.source_columns
    } | {
        f"{relationship.target_table}.{column}"
        for relationship in context.relationships
        for column in relationship.target_columns
    }
    relevant_columns = set(context.selected_columns) | join_columns

    print("\nRelevant tables and columns:")
    for table in context.tables:
        print(f"\n{table.name}: {table.description}")
        for column in table.columns:
            qualified_name = f"{table.name}.{column.name}"
            if qualified_name not in relevant_columns:
                continue
            kind = "selected" if qualified_name in context.selected_columns else "join key"
            description = f" — {column.description}" if column.description else ""
            print(f"  {column.name} ({column.data_type}, {kind}){description}")

    print("\nRelationships between selected tables:")
    if not context.relationships:
        print("  None")
    for relationship in context.relationships:
        source = ", ".join(relationship.source_columns)
        target = ", ".join(relationship.target_columns)
        print(
            f"  {relationship.source_table}.{source} -> "
            f"{relationship.target_table}.{target}"
        )

    sql_draft = generate_sql_draft(
        question,
        context.tables,
        context.relationships,
        context.selected_columns,
    )
    print("\nSQL draft (not executed):")
    print(sql_draft)


if __name__ == "__main__":
    main()
