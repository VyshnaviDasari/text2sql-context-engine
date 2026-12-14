import json
import unittest
from unittest.mock import patch

from text2sql_context.schema import ColumnMetadata, ForeignKeyMetadata, TableMetadata
from text2sql_context.sql_generation import generate_sql_draft


class GenerateSqlDraftTests(unittest.TestCase):
    # Fake Ollama's HTTP response so tests run without a model server.

    def setUp(self) -> None:
        # Provide a small schema and join path for a question about regional units.
        self.tables = (
            TableMetadata(
                "customers",
                (
                    ColumnMetadata("customer_id", "bigint", False),
                    ColumnMetadata("region", "text", False, "Customer region."),
                ),
                "Customers who place orders.",
            ),
            TableMetadata(
                "orders",
                (
                    ColumnMetadata("order_id", "bigint", False),
                    ColumnMetadata("customer_id", "bigint", False),
                ),
                "Customer orders.",
            ),
            TableMetadata(
                "order_items",
                (
                    ColumnMetadata("order_id", "bigint", False),
                    ColumnMetadata("quantity", "integer", False, "Units on the line."),
                ),
                "Product lines in orders.",
            ),
        )
        self.relationships = (
            ForeignKeyMetadata(
                "items_order_fk",
                "order_items",
                ("order_id",),
                "orders",
                ("order_id",),
            ),
            ForeignKeyMetadata(
                "orders_customer_fk",
                "orders",
                ("customer_id",),
                "customers",
                ("customer_id",),
            ),
        )

    def test_sends_retrieved_context_and_returns_sql_text(self) -> None:
        # The SQL step receives only selected columns and join-key columns.
        expected_sql = (
            "SELECT c.region, SUM(oi.quantity) "
            "FROM public.customers AS c ..."
        )
        response_data = {
            "message": {"content": json.dumps({"sql": expected_sql})}
        }

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return json.dumps(response_data).encode("utf-8")

        with patch(
            "text2sql_context.sql_generation.urlopen",
            return_value=FakeResponse(),
        ) as call:
            result = generate_sql_draft(
                "How many units for each customer region?",
                self.tables,
                self.relationships,
                ("customers.region", "order_items.quantity"),
                model="gemma3:4b",
            )

        self.assertEqual(result, expected_sql)
        request = call.call_args.args[0]
        request_body = json.loads(request.data)
        self.assertEqual(request_body["model"], "gemma3:4b")
        prompt = json.loads(request_body["messages"][1]["content"])
        table_context = {
            table["name"]: table for table in prompt["schema_context"]["tables"]
        }
        self.assertEqual(
            {column["name"] for column in table_context["customers"]["columns"]},
            {"customer_id", "region"},
        )
        self.assertEqual(
            {column["name"] for column in table_context["order_items"]["columns"]},
            {"order_id", "quantity"},
        )
        self.assertIn("will not be executed automatically", request_body["messages"][0]["content"])
        self.assertIn("Question: How many completed orders were placed?", request_body["messages"][0]["content"])
        self.assertIn(
            "Question: How many distinct customers placed completed orders?",
            request_body["messages"][0]["content"],
        )
        self.assertNotIn(
            "not an order identifier",
            request_body["messages"][0]["content"],
        )

    def test_rejects_empty_sql_response(self) -> None:
        # An empty model response is an error, not a successful SQL draft.
        response_data = {"message": {"content": json.dumps({"sql": " "})}}

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return json.dumps(response_data).encode("utf-8")

        with patch(
            "text2sql_context.sql_generation.urlopen",
            return_value=FakeResponse(),
        ):
            with self.assertRaisesRegex(RuntimeError, "non-empty SQL"):
                generate_sql_draft(
                    "Show customer regions",
                    self.tables,
                    self.relationships,
                    ("customers.region",),
                )


if __name__ == "__main__":
    unittest.main()
