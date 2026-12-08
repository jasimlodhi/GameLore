"""Open a Postgres connection from DATABASE_URL."""

import psycopg
from pgvector.psycopg import register_vector

from app.config import get_settings


def connect(*, vector: bool = True) -> psycopg.Connection:
    """Connect to the configured database.

    vector=True teaches psycopg to send/receive pgvector values as numpy arrays.
    It needs the extension to exist, so migrations connect with vector=False.
    """
    url = get_settings().database_url
    if url is None or not url.get_secret_value():
        raise SystemExit("DATABASE_URL is not set. Add it to backend/.env (see .env.example).")
    conn = psycopg.connect(url.get_secret_value(), connect_timeout=15, application_name="gamelore")
    if vector:
        register_vector(conn)
    return conn
