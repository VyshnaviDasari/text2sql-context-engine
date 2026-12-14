import unittest

from text2sql_context.ollama_client import SchemaSelection
from text2sql_context.retrieval import retrieve_context, retrieve_context_from_selection
from text2sql_context.schema import (
    ForeignKeyMetadata,
    SchemaMetadata,
    TableMetadata,
    ColumnMetadata,
)


class RetrieveContextTests(unittest.TestCase):
    # Test literal retrieval without needing a database or an LLM.

    def setUp(self) -> None:
        # Create a small in-memory schema so tests do not need PostgreSQL.
        customers = TableMetadata(
            name="customers",
            description="People who place orders.",
            columns=(
                ColumnMetadata("customer_id", "bigint", False),
                ColumnMetadata("region", "text", False, "Business region."),
            ),
        )
        orders = TableMetadata(
            name="orders",
            description="A customer's order and its status.",
            columns=(
                ColumnMetadata("order_id", "bigint", False),
                ColumnMetadata("customer_id", "bigint", False),
                ColumnMetadata("status", "text", False, "Order status."),
            ),
        )
        order_items = TableMetadata(
            name="order_items",
            description="Product lines in an order.",
            columns=(
                ColumnMetadata("order_id", "bigint", False),
                ColumnMetadata("quantity", "integer", False, "Number of units."),
                ColumnMetadata("unit_price", "numeric", False, "Price per unit."),
            ),
        )
        self.schema = SchemaMetadata(
            tables=(customers, orders, order_items),
            relationships=(
                ForeignKeyMetadata(
                    "orders_customer_fk",
                    "orders",
                    ("customer_id",),
                    "customers",
                    ("customer_id",),
                ),
                ForeignKeyMetadata(
                    "items_order_fk",
                    "order_items",
                    ("order_id",),
                    "orders",
                    ("order_id",),
                ),
            ),
        )

    def test_selects_tables_and_relationships_matching_question(self) -> None:
        # A question about orders and customer region should include their link.
        result = retrieve_context("Show orders by customer region", self.schema)

        self.assertEqual(
            {table.name for table in result.tables},
            {"customers", "orders"},
        )
        self.assertEqual(len(result.relationships), 1)
        self.assertEqual(result.relationships[0].name, "orders_customer_fk")

    def test_includes_column_description_matches(self) -> None:
        # A word in a column description can select that column's table.
        result = retrieve_context("How many units?", self.schema)

        self.assertEqual([table.name for table in result.tables], ["order_items"])

    def test_includes_intermediate_table_for_join_path(self) -> None:
        # Items and customers are connected through orders, so include that bridge.
        result = retrieve_context("How many units for each customer region?", self.schema)

        self.assertEqual(
            {table.name for table in result.tables},
            {"customers", "orders", "order_items"},
        )
        self.assertEqual(
            {relationship.name for relationship in result.relationships},
            {"orders_customer_fk", "items_order_fk"},
        )

    def test_model_selection_uses_code_to_add_join_path(self) -> None:
        # The model selects endpoint tables; Python adds the required middle table.
        selection = SchemaSelection(
            tables=(),
            columns=("customers.region", "order_items.quantity"),
        )
        result = retrieve_context_from_selection(
            self.schema,
            selection.tables,
            selection.columns,
        )

        self.assertEqual(
            {table.name for table in result.tables},
            {"customers", "orders", "order_items"},
        )
        self.assertEqual(len(result.relationships), 2)

    def test_rejects_model_selection_with_unknown_names(self) -> None:
        # Model output is a proposal and must match real schema names.
        with self.assertRaisesRegex(ValueError, "Unknown selected tables"):
            retrieve_context_from_selection(self.schema, ("invented_table",), ())

    def test_returns_empty_context_when_nothing_matches(self) -> None:
        # Unrelated words should not select a table by accident.
        result = retrieve_context("weather forecast", self.schema)

        self.assertEqual(result.tables, ())
        self.assertEqual(result.relationships, ())

    def test_ignores_empty_question(self) -> None:
        # Whitespace-only input should produce an empty context.
        result = retrieve_context("  ", self.schema)

        self.assertEqual(result.tables, ())
        self.assertEqual(result.relationships, ())


if __name__ == "__main__":
    unittest.main()
