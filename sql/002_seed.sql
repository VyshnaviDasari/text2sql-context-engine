-- Insert predictable sample rows so we can practice queries with known answers.
-- This file is not idempotent: running it again adds duplicate sample records.
INSERT INTO public.customers (customer_name, region)
VALUES
    ('Nora Patel', 'North'),
    ('Liam Carter', 'South'),
    ('Maya Thompson', 'West');

INSERT INTO public.products (product_name, category)
VALUES
    ('Trail Bottle', 'Outdoor'),
    ('Desk Lamp', 'Home'),
    ('Wireless Mouse', 'Electronics');

-- Look up generated customer IDs by name instead of assuming their numeric values.
INSERT INTO public.orders (customer_id, order_date, status)
SELECT c.customer_id, v.order_date, v.status
FROM (
    VALUES
        ('Nora Patel', DATE '2025-01-05', 'completed'),
        ('Liam Carter', DATE '2025-01-05', 'completed'),
        ('Nora Patel', DATE '2025-01-06', 'cancelled'),
        ('Maya Thompson', DATE '2025-02-01', 'completed')
) AS v(customer_name, order_date, status)
JOIN public.customers AS c
    ON c.customer_name = v.customer_name;

-- Look up both generated order and product IDs by joining to their sample names.
INSERT INTO public.order_items (order_id, product_id, quantity, unit_price)
SELECT o.order_id, p.product_id, v.quantity, v.unit_price
FROM (
    VALUES
        ('Nora Patel', DATE '2025-01-05', 'Trail Bottle', 2, 18.00),
        ('Nora Patel', DATE '2025-01-05', 'Desk Lamp', 1, 45.00),
        ('Liam Carter', DATE '2025-01-05', 'Wireless Mouse', 1, 25.00),
        ('Nora Patel', DATE '2025-01-06', 'Trail Bottle', 1, 18.00),
        ('Maya Thompson', DATE '2025-02-01', 'Wireless Mouse', 2, 25.00)
) AS v(customer_name, order_date, product_name, quantity, unit_price)
JOIN public.customers AS c
    ON c.customer_name = v.customer_name
JOIN public.orders AS o
    ON o.customer_id = c.customer_id
    AND o.order_date = v.order_date
JOIN public.products AS p
    ON p.product_name = v.product_name;
