import json
import unittest
from unittest.mock import patch

from text2sql_context.ollama_client import select_schema_items
from text2sql_context.schema import ColumnMetadata, SchemaMetadata, TableMetadata


class OllamaSchemaSelectionTests(unittest.TestCase):
    # Fake the HTTP response so these tests do not require a running model.

    def setUp(self) -> None:
        # Give the selector a tiny schema whose names form the allowed choices.
        self.schema = SchemaMetadata(
            tables=(
                TableMetadata(
                    "customers",
                    (
                        ColumnMetadata("customer_id", "bigint", False),
                        ColumnMetadata("region", "text", False, "Customer's region."),
                    ),
                    "People who place orders.",
                ),
            ),
            relationships=(),
        )

    def test_sends_schema_and_returns_model_selection(self) -> None:
        # The model can select only names listed in the dynamic response schema.
        response_data = {
            "message": {
                "content": json.dumps(
                    {
                        "tables": ["customers"],
                        "columns": ["customers.region"],
                    }
                )
            }
        }

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return json.dumps(response_data).encode("utf-8")

        with patch("text2sql_context.ollama_client.urlopen", return_value=FakeResponse()) as call:
            result = select_schema_items(
                "Which customer regions?",
                self.schema,
                model="gemma3:4b",
            )

        self.assertEqual(result.tables, ("customers",))
        self.assertEqual(result.columns, ("customers.region",))
        request = call.call_args.args[0]
        request_body = json.loads(request.data)
        self.assertEqual(request_body["model"], "gemma3:4b")
        self.assertEqual(
            request_body["format"]["properties"]["tables"]["items"]["enum"],
            ["customers"],
        )
        self.assertIn("database_schema", request_body["messages"][1]["content"])

    def test_rejects_names_not_in_database_schema(self) -> None:
        # Even if the model response is malformed, Python rejects invented names.
        response_data = {
            "message": {
                "content": json.dumps(
                    {"tables": ["payments"], "columns": ["payments.amount"]}
                )
            }
        }

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return json.dumps(response_data).encode("utf-8")

        with patch(
            "text2sql_context.ollama_client.urlopen",
            return_value=FakeResponse(),
        ):
            with self.assertRaisesRegex(RuntimeError, "unknown schema names"):
                select_schema_items("How much are payments?", self.schema)


if __name__ == "__main__":
    unittest.main()
