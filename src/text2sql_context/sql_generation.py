import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from text2sql_context.schema import ForeignKeyMetadata, TableMetadata


def generate_sql_draft(
    question: str,
    tables: tuple[TableMetadata, ...],
    relationships: tuple[ForeignKeyMetadata, ...],
    selected_columns: tuple[str, ...],
    *,
    model: str | None = None,
    host: str | None = None,
    timeout: float = 120,
) -> str:
    # Ask Ollama to draft SQL using only the schema context already retrieved.
    # This function returns text and never sends SQL to PostgreSQL.
    model_name = model or os.environ.get("TEXT2SQL_OLLAMA_MODEL", "gemma3:4b")
    ollama_host = (
        host or os.environ.get("OLLAMA_HOST", "http://localhost:11434")
    ).rstrip("/")

    schema_context = {
        "tables": [
            {
                "name": table.name,
                "description": table.description,
                "columns": [
                    {
                        "name": column.name,
                        "type": column.data_type,
                        "description": column.description,
                    }
                    for column in table.columns
                    if f"{table.name}.{column.name}" in selected_columns
                    or any(
                        f"{table.name}.{column.name}" in (
                            f"{relationship.source_table}.{source_column}"
                            for source_column in relationship.source_columns
                        )
                        or f"{table.name}.{column.name}" in (
                            f"{relationship.target_table}.{target_column}"
                            for target_column in relationship.target_columns
                        )
                        for relationship in relationships
                    )
                ],
            }
            for table in tables
        ],
        "relationships": [
            {
                "from_table": relationship.source_table,
                "from_columns": relationship.source_columns,
                "to_table": relationship.target_table,
                "to_columns": relationship.target_columns,
            }
            for relationship in relationships
        ],
    }

    response_format = {
        "type": "object",
        "properties": {"sql": {"type": "string"}},
        "required": ["sql"],
        "additionalProperties": False,
    }
    request_body = {
        "model": model_name,
        "stream": False,
        "format": response_format,
        "options": {"temperature": 0},
        "messages": [
            {
                "role": "system",
                "content": (
                    "Draft one PostgreSQL query that answers the user's question. "
                    "Use only the supplied tables, columns, and foreign-key joins. "
                    "Return a single read-only SELECT statement in the sql field. "
                    "Do not include markdown fences or explanatory text in sql. "
                    "This is only a draft and will not be executed automatically.\n\n"
                    "Examples using the sample commerce schema:\n"
                    "Question: How many completed orders were placed?\n"
                    "SQL: SELECT COUNT(DISTINCT o.order_id) AS order_count "
                    "FROM public.orders AS o WHERE o.status = 'completed';\n\n"
                    "Question: How many distinct customers placed completed orders?\n"
                    "SQL: SELECT COUNT(DISTINCT o.customer_id) AS customer_count "
                    "FROM public.orders AS o WHERE o.status = 'completed';\n\n"
                    "These examples illustrate that the counted column must identify "
                    "the entity requested. Adapt the pattern to the supplied schema."
                ),
            },
            {
                "role": "user",
                "content": json.dumps(
                    {"question": question, "schema_context": schema_context}
                ),
            },
        ],
    }
    request = Request(
        f"{ollama_host}/api/chat",
        data=json.dumps(request_body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urlopen(request, timeout=timeout) as response:
            response_body = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        raise RuntimeError(f"Ollama returned HTTP {error.code}.") from error
    except URLError as error:
        raise RuntimeError(
            f"Could not connect to Ollama at {ollama_host}: {error.reason}"
        ) from error
    except TimeoutError as error:
        raise RuntimeError(f"Ollama request timed out after {timeout} seconds.") from error
    except json.JSONDecodeError as error:
        raise RuntimeError("Ollama returned an invalid JSON response.") from error

    try:
        content = response_body["message"]["content"]
        result = json.loads(content)
    except (KeyError, TypeError, json.JSONDecodeError) as error:
        raise RuntimeError("Ollama response did not contain valid SQL JSON.") from error

    sql = result.get("sql") if isinstance(result, dict) else None
    if not isinstance(sql, str) or not sql.strip():
        raise RuntimeError("Ollama response must contain a non-empty SQL string.")
    return sql.strip()
