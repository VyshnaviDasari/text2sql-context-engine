-- A schema is a named space inside a database. Keep app context separate from
-- the sample business tables, which are in the public schema.
CREATE SCHEMA IF NOT EXISTS text2sql_context;

-- Store one business description for each table. The two-part primary key means
-- the schema name plus table name together identify that table.
CREATE TABLE IF NOT EXISTS text2sql_context.table_descriptions (
    table_schema TEXT NOT NULL,
    table_name TEXT NOT NULL,
    description TEXT NOT NULL,
    -- Record whether a person or an LLM wrote the description and its review state.
    source TEXT NOT NULL CHECK (source IN ('human', 'llm')),
    review_status TEXT NOT NULL CHECK (review_status IN ('draft', 'approved')),
    -- PostgreSQL fills in the current time when a description is inserted.
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (table_schema, table_name)
);

-- Store business meaning for each column. Its three-part primary key identifies
-- one column by schema, table, and column name.
CREATE TABLE IF NOT EXISTS text2sql_context.column_descriptions (
    table_schema TEXT NOT NULL,
    table_name TEXT NOT NULL,
    column_name TEXT NOT NULL,
    description TEXT NOT NULL,
    source TEXT NOT NULL CHECK (source IN ('human', 'llm')),
    review_status TEXT NOT NULL CHECK (review_status IN ('draft', 'approved')),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (table_schema, table_name, column_name),
    -- Keep each column description attached to its table description.
    -- ON DELETE CASCADE removes these descriptions if that parent row is deleted.
    FOREIGN KEY (table_schema, table_name)
        REFERENCES text2sql_context.table_descriptions (table_schema, table_name)
        ON DELETE CASCADE
);

-- Let the application's restricted role read context, but not change it.
GRANT USAGE ON SCHEMA text2sql_context TO text2sql_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA text2sql_context TO text2sql_reader;
ALTER DEFAULT PRIVILEGES FOR ROLE vyshnavi IN SCHEMA text2sql_context
    GRANT SELECT ON TABLES TO text2sql_reader;
