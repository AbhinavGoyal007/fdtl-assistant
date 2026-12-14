"""Database connection and schema setup."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row

from . import config


@contextmanager
def connect() -> Iterator[psycopg.Connection]:
    with psycopg.connect(config.DATABASE_URL, row_factory=dict_row) as conn:
        register_vector(conn)
        yield conn


def create_schema() -> None:
    sql = (Path(__file__).parent / "schema.sql").read_text(encoding="utf-8")
    with psycopg.connect(config.DATABASE_URL) as conn:
        conn.execute(sql)
