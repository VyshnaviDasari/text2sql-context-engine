-- Add human-reviewed descriptions for the sample tables.
-- ON CONFLICT updates matching rows instead of inserting duplicates. Rerunning
-- this seed file restores these example descriptions if someone edited them.
INSERT INTO text2sql_context.table_descriptions
    (table_schema, table_name, description, source, review_status)
VALUES
    ('public', 'customers', 'A person or organization that places orders.', 'human', 'approved'),
    ('public', 'order_items', 'Individual product lines belonging to an order. Each row records the quantity and unit price charged for one product in that order.', 'human', 'approved'),
    ('public', 'orders', 'A customer''s order, including its date and current status.', 'human', 'approved'),
    ('public', 'products', 'A product that can be included in an order.', 'human', 'approved')
ON CONFLICT (table_schema, table_name) DO UPDATE
SET description = EXCLUDED.description,
    source = EXCLUDED.source,
    review_status = EXCLUDED.review_status,
    updated_at = now();

-- Add human-reviewed descriptions for the sample columns.
INSERT INTO text2sql_context.column_descriptions
    (table_schema, table_name, column_name, description, source, review_status)
VALUES
    ('public', 'customers', 'customer_id', 'Unique identifier for a customer.', 'human', 'approved'),
    ('public', 'customers', 'customer_name', 'Name of the customer.', 'human', 'approved'),
    ('public', 'customers', 'region', 'Business region associated with the customer.', 'human', 'approved'),
    ('public', 'order_items', 'order_item_id', 'Unique identifier for an order line.', 'human', 'approved'),
    ('public', 'order_items', 'order_id', 'Identifier of the order that contains this line.', 'human', 'approved'),
    ('public', 'order_items', 'product_id', 'Identifier of the product on this line.', 'human', 'approved'),
    ('public', 'order_items', 'quantity', 'Number of units of the product on this order line.', 'human', 'approved'),
    ('public', 'order_items', 'unit_price', 'Price per unit recorded for this order line.', 'human', 'approved'),
    ('public', 'orders', 'order_id', 'Unique identifier for an order.', 'human', 'approved'),
    ('public', 'orders', 'customer_id', 'Identifier of the customer who placed the order.', 'human', 'approved'),
    ('public', 'orders', 'order_date', 'Calendar date when the order was placed.', 'human', 'approved'),
    ('public', 'orders', 'status', 'Order status: pending, completed, cancelled, or refunded.', 'human', 'approved'),
    ('public', 'products', 'product_id', 'Unique identifier for a product.', 'human', 'approved'),
    ('public', 'products', 'product_name', 'Name of the product.', 'human', 'approved'),
    ('public', 'products', 'category', 'Business category assigned to the product.', 'human', 'approved')
ON CONFLICT (table_schema, table_name, column_name) DO UPDATE
SET description = EXCLUDED.description,
    source = EXCLUDED.source,
    review_status = EXCLUDED.review_status,
    updated_at = now();
