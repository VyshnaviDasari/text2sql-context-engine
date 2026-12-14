import unittest

from text2sql_context.schema import (
    add_business_descriptions,
    build_business_descriptions,
    build_schema_metadata,
    load_schema,
)


class BuildSchemaMetadataTests(unittest.TestCase):
    # Test metadata assembly without connecting to a live PostgreSQL database.

    def test_builds_tables_and_composite_relationships(self) -> None:
        # Columns sharing one constraint should be grouped into a composite key.
        metadata = build_schema_metadata(
            [
                ("orders", "store_id", "bigint", "NO"),
                ("orders", "order_id", "bigint", "NO"),
                ("order_items", "store_id", "bigint", "NO"),
                ("order_items", "order_id", "bigint", "NO"),
                ("order_items", "note", "text", "YES"),
            ],
            [
                ("order_items_order_fkey", "order_items", "store_id", "orders", "store_id"),
                ("order_items_order_fkey", "order_items", "order_id", "orders", "order_id"),
            ],
        )

        self.assertTrue(metadata.tables[1].columns[-1].nullable)
        self.assertEqual(len(metadata.relationships), 1)
        relationship = metadata.relationships[0]
        self.assertEqual(relationship.source_table, "order_items")
        self.assertEqual(relationship.target_table, "orders")
        self.assertEqual(relationship.source_columns, ("store_id", "order_id"))
        self.assertEqual(relationship.target_columns, ("store_id", "order_id"))

    def test_supports_schema_without_foreign_keys(self) -> None:
        # A table is still valid metadata when it has no foreign keys.
        metadata = build_schema_metadata(
            [("products", "product_id", "bigint", "NO")],
            [],
        )

        self.assertEqual(metadata.tables[0].name, "products")
        self.assertEqual(metadata.relationships, ())

    def test_attaches_business_descriptions(self) -> None:
        # Descriptions should be added to matching tables and columns.
        metadata = build_schema_metadata(
            [
                ("products", "product_id", "bigint", "NO"),
                ("products", "product_name", "text", "NO"),
            ],
            [],
        )

        enriched = add_business_descriptions(
            metadata,
            {
                "products": {
                    "description": "Products sold by the business.",
                    "columns": {"product_name": "The product's display name."},
                }
            },
        )

        self.assertEqual(enriched.tables[0].description, "Products sold by the business.")
        self.assertEqual(enriched.tables[0].columns[1].description, "The product's display name.")
        self.assertEqual(enriched.tables[0].columns[0].description, "")

    def test_rejects_descriptions_for_unknown_columns(self) -> None:
        # A typo or stale column description should produce a clear error.
        metadata = build_schema_metadata(
            [("products", "product_id", "bigint", "NO")],
            [],
        )

        with self.assertRaisesRegex(ValueError, "unknown columns"):
            add_business_descriptions(
                metadata,
                {"products": {"columns": {"missing_column": "Not in the database."}}},
            )

    def test_builds_description_mapping_from_database_rows(self) -> None:
        # Separate database results should become one nested description mapping.
        descriptions = build_business_descriptions(
            [("products", "Products sold by the business.")],
            [("products", "product_name", "The product's display name.")],
        )

        self.assertEqual(
            descriptions["products"]["description"],
            "Products sold by the business.",
        )
        self.assertEqual(
            descriptions["products"]["columns"]["product_name"],
            "The product's display name.",
        )

    def test_load_schema_reads_all_metadata_sources(self) -> None:
        # The loader should combine all four query results into complete metadata.
        query_results = {
            "information_schema.columns": [
                ("products", "product_id", "bigint", "NO"),
                ("products", "product_name", "text", "NO"),
            ],
            "pg_catalog.pg_constraint": [],
            "text2sql_context.table_descriptions": [
                ("products", "Products sold by the business.")
            ],
            "text2sql_context.column_descriptions": [
                ("products", "product_name", "The product's display name.")
            ],
        }

        class FakeResult:
            def __init__(self, rows):
                # Hold pretend database rows for one fake query result.
                self.rows = rows

            def fetchall(self):
                # Match Psycopg's fetchall method by returning all fake rows.
                return self.rows

        class FakeConnection:
            def execute(self, query):
                # Return test rows for the query type requested by the loader.
                for marker, rows in query_results.items():
                    if marker in query:
                        return FakeResult(rows)
                self.fail(f"Unexpected query: {query}")

            def fail(self, message):
                # Fail if the loader runs a query the test did not expect.
                raise AssertionError(message)

        metadata = load_schema(FakeConnection())

        self.assertEqual(metadata.tables[0].name, "products")
        self.assertEqual(metadata.tables[0].description, "Products sold by the business.")
        self.assertEqual(
            metadata.tables[0].columns[1].description,
            "The product's display name.",
        )


if __name__ == "__main__":
    unittest.main()
