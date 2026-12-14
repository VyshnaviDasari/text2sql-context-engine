from dataclasses import asdict, dataclass
import json

from psycopg import Connection

from text2sql_context.db import connect_db


@dataclass(frozen=True)
class ColumnMetadata:
    # Database facts and optional business meaning for one column.

    name: str
    data_type: str
    nullable: bool
    description: str = ""


@dataclass(frozen=True)
class TableMetadata:
    # A table together with its columns and optional business description.

    name: str
    columns: tuple[ColumnMetadata, ...]
    description: str = ""


@dataclass(frozen=True)
class ForeignKeyMetadata:
    # A database-defined link from one or more columns to another table.

    name: str
    source_table: str
    source_columns: tuple[str, ...]
    target_table: str
    target_columns: tuple[str, ...]


@dataclass(frozen=True)
class SchemaMetadata:
    # All discovered tables and foreign-key links for the selected schema.

    tables: tuple[TableMetadata, ...]
    relationships: tuple[ForeignKeyMetadata, ...]


# Read the public schema's table/column structure, not the rows of business data.
# information_schema is a built-in PostgreSQL metadata area.
SCHEMA_QUERY = """
SELECT table_name, column_name, data_type, is_nullable
FROM information_schema.columns
WHERE table_schema = 'public'
ORDER BY table_name, ordinal_position;
"""

# PostgreSQL stores foreign-key details in pg_catalog. The joins below translate
# its internal table/column identifiers into readable names. WITH ORDINALITY
# keeps the positions of columns so composite keys are paired in the right order.
RELATIONSHIPS_QUERY = """
SELECT
    constraint_info.conname AS constraint_name,
    source_table.relname AS source_table,
    source_column.attname AS source_column,
    target_table.relname AS target_table,
    target_column.attname AS target_column
FROM pg_catalog.pg_constraint AS constraint_info
JOIN pg_catalog.pg_class AS source_table
    ON source_table.oid = constraint_info.conrelid
JOIN pg_catalog.pg_namespace AS source_schema
    ON source_schema.oid = source_table.relnamespace
JOIN pg_catalog.pg_class AS target_table
    ON target_table.oid = constraint_info.confrelid
JOIN pg_catalog.pg_namespace AS target_schema
    ON target_schema.oid = target_table.relnamespace
JOIN LATERAL unnest(constraint_info.conkey)
    WITH ORDINALITY AS source_key(attribute_number, position)
    ON true
JOIN LATERAL unnest(constraint_info.confkey)
    WITH ORDINALITY AS target_key(attribute_number, position)
    ON target_key.position = source_key.position
JOIN pg_catalog.pg_attribute AS source_column
    ON source_column.attrelid = source_table.oid
    AND source_column.attnum = source_key.attribute_number
JOIN pg_catalog.pg_attribute AS target_column
    ON target_column.attrelid = target_table.oid
    AND target_column.attnum = target_key.attribute_number
WHERE constraint_info.contype = 'f'
    AND source_schema.nspname = 'public'
    AND target_schema.nspname = 'public'
ORDER BY constraint_info.conname, source_key.position;
"""

# Read only human-reviewed/approved descriptions; LLM drafts must not silently
# become trusted guidance for SQL generation.
TABLE_DESCRIPTIONS_QUERY = """
SELECT table_name, description
FROM text2sql_context.table_descriptions
WHERE table_schema = 'public'
    AND review_status = 'approved'
ORDER BY table_name;
"""

# Get approved descriptions for individual columns using the same review rule.
COLUMN_DESCRIPTIONS_QUERY = """
SELECT table_name, column_name, description
FROM text2sql_context.column_descriptions
WHERE table_schema = 'public'
    AND review_status = 'approved'
ORDER BY table_name, column_name;
"""


def build_schema_metadata(
    column_rows: list[tuple[str, str, str, str]],
    relationship_rows: list[tuple[str, str, str, str, str]],
) -> SchemaMetadata:
    # Turn PostgreSQL rows into structured table and relationship objects.
    # Each column row describes one column. Rows with the same foreign-key
    # constraint are grouped so composite keys stay together.
    columns_by_table: dict[str, list[ColumnMetadata]] = {}
    for table_name, column_name, data_type, is_nullable in column_rows:
        columns_by_table.setdefault(table_name, []).append(
            ColumnMetadata(
                name=column_name,
                data_type=data_type,
                nullable=is_nullable == "YES",
            )
        )

    relationships_by_key: dict[
        tuple[str, str, str],
        dict[str, list[str]],
    ] = {}
    for (
        constraint_name,
        source_table,
        source_column,
        target_table,
        target_column,
    ) in relationship_rows:
        key = (constraint_name, source_table, target_table)
        relationship = relationships_by_key.setdefault(
            key,
            {"source_columns": [], "target_columns": []},
        )
        relationship["source_columns"].append(source_column)
        relationship["target_columns"].append(target_column)

    tables = tuple(
        TableMetadata(name=table_name, columns=tuple(columns))
        for table_name, columns in columns_by_table.items()
    )
    relationships = tuple(
        ForeignKeyMetadata(
            name=key[0],
            source_table=key[1],
            source_columns=tuple(value["source_columns"]),
            target_table=key[2],
            target_columns=tuple(value["target_columns"]),
        )
        for key, value in relationships_by_key.items()
    )
    return SchemaMetadata(tables=tables, relationships=relationships)


def build_business_descriptions(
    table_rows: list[tuple[str, str]],
    column_rows: list[tuple[str, str, str]],
) -> dict[str, dict[str, object]]:
    # Combine separate table and column description results into one mapping,
    # grouped by table so descriptions can be attached to matching metadata.
    descriptions: dict[str, dict[str, object]] = {
        table_name: {"description": description, "columns": {}}
        for table_name, description in table_rows
    }
    for table_name, column_name, description in column_rows:
        table_context = descriptions.setdefault(
            table_name,
            {"description": "", "columns": {}},
        )
        column_context = table_context["columns"]
        if not isinstance(column_context, dict):
            raise ValueError(f"Column descriptions for table {table_name!r} must be an object.")
        column_context[column_name] = description
    return descriptions


def add_business_descriptions(
    schema: SchemaMetadata,
    descriptions: dict[str, dict[str, object]],
) -> SchemaMetadata:
    # Return a copy of the schema with business descriptions attached.
    # Check that every described table and column exists, catching stale
    # descriptions after database changes instead of silently ignoring them.
    known_tables = {table.name for table in schema.tables}
    unknown_tables = descriptions.keys() - known_tables
    if unknown_tables:
        raise ValueError(f"Descriptions reference unknown tables: {sorted(unknown_tables)}")

    enriched_tables = []
    for table in schema.tables:
        table_descriptions = descriptions.get(table.name, {})
        if not isinstance(table_descriptions, dict):
            raise ValueError(f"Descriptions for table {table.name!r} must be an object.")
        table_description = table_descriptions.get("description", "")
        column_descriptions = table_descriptions.get("columns", {})
        if not isinstance(table_description, str):
            raise ValueError(f"Description for table {table.name!r} must be a string.")
        if not isinstance(column_descriptions, dict):
            raise ValueError(f"Column descriptions for table {table.name!r} must be an object.")

        known_columns = {column.name for column in table.columns}
        unknown_columns = column_descriptions.keys() - known_columns
        if unknown_columns:
            raise ValueError(
                f"Descriptions for {table.name!r} reference unknown columns: "
                f"{sorted(unknown_columns)}"
            )

        enriched_columns = []
        for column in table.columns:
            description = column_descriptions.get(column.name, "")
            if not isinstance(description, str):
                raise ValueError(
                    f"Description for {table.name}.{column.name} must be a string."
                )
            enriched_columns.append(
                ColumnMetadata(
                    name=column.name,
                    data_type=column.data_type,
                    nullable=column.nullable,
                    description=description,
                )
            )
        enriched_tables.append(
            TableMetadata(
                name=table.name,
                columns=tuple(enriched_columns),
                description=table_description,
            )
        )
    return SchemaMetadata(
        tables=tuple(enriched_tables),
        relationships=schema.relationships,
    )


def load_schema(connection: Connection) -> SchemaMetadata:
    # Read table/column definitions, foreign-key links, and approved descriptions
    # into one metadata object. This does not fetch customer or order records.
    columns = connection.execute(SCHEMA_QUERY).fetchall()
    relationships = connection.execute(RELATIONSHIPS_QUERY).fetchall()
    table_descriptions = connection.execute(TABLE_DESCRIPTIONS_QUERY).fetchall()
    column_descriptions = connection.execute(COLUMN_DESCRIPTIONS_QUERY).fetchall()

    if not columns:
        raise ValueError("No visible columns found in the public schema.")

    schema = build_schema_metadata(columns, relationships)
    descriptions = build_business_descriptions(table_descriptions, column_descriptions)
    return add_business_descriptions(schema, descriptions)


def main() -> None:
    # Print the loaded metadata as formatted JSON so it is easy to inspect.
    with connect_db() as connection:
        schema = load_schema(connection)
    print(json.dumps(asdict(schema), indent=2))


if __name__ == "__main__":
    main()
