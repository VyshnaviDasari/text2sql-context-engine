from dataclasses import dataclass
from time import perf_counter

from text2sql_context.db import connect_db
from text2sql_context.ollama_client import select_schema_items
from text2sql_context.retrieval import retrieve_context_from_selection
from text2sql_context.schema import SchemaMetadata, load_schema
from text2sql_context.sql_generation import generate_sql_draft


@dataclass(frozen=True)
class EvaluationCase:
    # A hand-written question with the schema items we expect the model to select.

    name: str
    question: str
    expected_tables: frozenset[str]
    expected_columns: frozenset[str]


@dataclass(frozen=True)
class SetScore:
    # Precision measures extra choices; recall measures missed expected choices.

    precision: float
    recall: float
    f1: float


EVALUATION_CASES = (
    EvaluationCase(
        name="units by region",
        question="How many units for each customer region?",
        expected_tables=frozenset({"customers", "order_items"}),
        expected_columns=frozenset(
            {"customers.region", "order_items.quantity"}
        ),
    ),
    EvaluationCase(
        name="distinct customers by region",
        question=(
            "For completed orders from January 1 through February 28, 2025, "
            "show total units and distinct customers for each region."
        ),
        expected_tables=frozenset({"customers", "orders", "order_items"}),
        expected_columns=frozenset(
            {
                "customers.region",
                "orders.order_date",
                "orders.status",
                "orders.customer_id",
                "order_items.quantity",
            }
        ),
    ),
    EvaluationCase(
        name="completed units by product category",
        question="Which product category has the most units in completed orders?",
        expected_tables=frozenset({"products", "orders", "order_items"}),
        expected_columns=frozenset(
            {"products.category", "orders.status", "order_items.quantity"}
        ),
    ),
)

MODEL_CANDIDATES = ("gemma3:4b", "llama3.2:latest")


def score_selection(
    expected: frozenset[str],
    predicted: frozenset[str],
) -> SetScore:
    # Compare predicted names to the hand-checked answer for one evaluation case.
    correct = len(expected & predicted)
    precision = correct / len(predicted) if predicted else float(not expected)
    recall = correct / len(expected) if expected else float(not predicted)
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision + recall
        else 0.0
    )
    return SetScore(precision=precision, recall=recall, f1=f1)


def _mean_score(scores: list[SetScore]) -> SetScore:
    # Average case scores so one question does not hide a failure on another.
    if not scores:
        return SetScore(0.0, 0.0, 0.0)
    return SetScore(
        precision=sum(score.precision for score in scores) / len(scores),
        recall=sum(score.recall for score in scores) / len(scores),
        f1=sum(score.f1 for score in scores) / len(scores),
    )


def evaluate_model(model: str, schema: SchemaMetadata) -> None:
    # Run every fixed question with one model and print comparable results.
    table_scores = []
    column_scores = []

    print(f"\n{'=' * 72}\nMODEL: {model}\n{'=' * 72}")
    for case in EVALUATION_CASES:
        started = perf_counter()
        selection = select_schema_items(case.question, schema, model=model)
        selection_seconds = perf_counter() - started

        table_score = score_selection(
            case.expected_tables,
            frozenset(selection.tables),
        )
        column_score = score_selection(
            case.expected_columns,
            frozenset(selection.columns),
        )
        table_scores.append(table_score)
        column_scores.append(column_score)

        context = retrieve_context_from_selection(
            schema,
            selection.tables,
            selection.columns,
        )
        sql_draft = generate_sql_draft(
            case.question,
            context.tables,
            context.relationships,
            context.selected_columns,
            model=model,
        )

        print(f"\nCase: {case.name}")
        print(f"Question: {case.question}")
        print(f"Selected tables: {sorted(selection.tables)}")
        print(f"Expected tables: {sorted(case.expected_tables)}")
        print(
            "Table selection P/R/F1: "
            f"{table_score.precision:.2f} / {table_score.recall:.2f} / "
            f"{table_score.f1:.2f}"
        )
        print(f"Selected columns: {sorted(selection.columns)}")
        print(f"Expected columns: {sorted(case.expected_columns)}")
        print(
            "Column selection P/R/F1: "
            f"{column_score.precision:.2f} / {column_score.recall:.2f} / "
            f"{column_score.f1:.2f}"
        )
        print(f"Schema-selection latency: {selection_seconds:.2f}s")
        print("SQL draft (manual review; not executed):")
        print(sql_draft)

    average_tables = _mean_score(table_scores)
    average_columns = _mean_score(column_scores)
    print("\nAverage table-selection P/R/F1: "
          f"{average_tables.precision:.2f} / {average_tables.recall:.2f} / "
          f"{average_tables.f1:.2f}")
    print("Average column-selection P/R/F1: "
          f"{average_columns.precision:.2f} / {average_columns.recall:.2f} / "
          f"{average_columns.f1:.2f}")


def main() -> None:
    # Use one loaded schema so every model sees identical database context.
    with connect_db() as connection:
        schema = load_schema(connection)

    for model in MODEL_CANDIDATES:
        evaluate_model(model, schema)


if __name__ == "__main__":
    main()
