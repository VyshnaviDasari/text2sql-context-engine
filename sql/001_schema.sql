-- Create a small commerce example for practicing schema discovery and Text-to-SQL.
-- "public" is the schema that holds the sample business tables.
CREATE TABLE public.products (
    -- Identity columns get a new unique number automatically for each row.
    product_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    product_name TEXT NOT NULL,
    category TEXT NOT NULL
);

CREATE TABLE public.customers (
    customer_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    customer_name TEXT NOT NULL,
    region TEXT NOT NULL
);

CREATE TABLE public.orders (
    order_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    -- This foreign key requires every order to belong to an existing customer.
    customer_id BIGINT NOT NULL REFERENCES public.customers (customer_id),
    order_date DATE NOT NULL,
    -- CHECK limits status values to the four states used by this sample.
    status TEXT NOT NULL CHECK (
        status IN ('pending', 'completed', 'cancelled', 'refunded')
    )
);

-- One order can contain many products; each row here is one product line.
-- Keeping unit_price here records what the customer paid at order time.
CREATE TABLE public.order_items (
    order_item_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_id BIGINT NOT NULL REFERENCES public.orders (order_id),
    product_id BIGINT NOT NULL REFERENCES public.products (product_id),
    -- These checks prevent zero/negative quantities and negative prices.
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    unit_price NUMERIC(12, 2) NOT NULL CHECK (unit_price >= 0)
);
