from getpass import getpass
import os

import psycopg


def connect_db() -> psycopg.Connection:
    # Open a PostgreSQL connection for the application.
    # TEXT2SQL_DB_* environment variables can override the local defaults.
    # Ask for the restricted reader role's password without displaying it.
    user = os.environ.get("TEXT2SQL_DB_USER", "text2sql_reader")
    password = os.environ.get("TEXT2SQL_DB_PASSWORD")
    if not password:
        password = getpass(f"Password for PostgreSQL role {user}: ")

    return psycopg.connect(
        host=os.environ.get("TEXT2SQL_DB_HOST", "localhost"),
        port=int(os.environ.get("TEXT2SQL_DB_PORT", "5432")),
        dbname=os.environ.get("TEXT2SQL_DB_NAME", "text2sql_dev"),
        user=user,
        password=password,
        # Stop waiting after five seconds if the local database cannot be reached.
        connect_timeout=5,
    )
