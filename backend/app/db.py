"""PostgreSQL access (psycopg 3 with a connection pool).

Each request gets one connection from the pool inside a transaction: it is
committed when the endpoint returns and rolled back if it raises, so a session
and its derived rows (layer 3) are saved together or not at all.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from typing import Any

import pandas as pd
import psycopg
from fastapi import HTTPException, Request, status
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool, PoolTimeout

log = logging.getLogger(__name__)

DB_UNAVAILABLE = "Database not available"
NO_SCHEMA = (
    "The database does not have the TrAIn schema: create it with `bash scripts/crear_bd_demo.sh` (T08)"
)


def create_pool(database_url: str) -> ConnectionPool:
    """The pool connects in the background, so the API starts even if the DB is down
    (``/health`` then reports ``database: false`` and other endpoints answer 503).

    Each connection is checked before it is lent: a hosted DB (Supabase, Neon) may close
    idle connections, and a dead one is replaced instead of failing the request."""
    return ConnectionPool(
        database_url,
        min_size=1,
        max_size=10,
        timeout=5,
        check=ConnectionPool.check_connection,
        kwargs={"row_factory": dict_row},
        open=False,
        name="train",
    )


def get_conn(request: Request) -> Iterator[psycopg.Connection]:
    """FastAPI dependency: one pooled connection, one transaction per request."""
    pool: ConnectionPool = request.app.state.pool
    try:
        with pool.connection() as conn:
            yield conn
    except (PoolTimeout, psycopg.OperationalError) as exc:
        log.warning("Database unavailable: %s", exc)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, DB_UNAVAILABLE) from exc
    except psycopg.errors.UndefinedTable as exc:
        log.warning("TrAIn schema missing: %s", exc)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, NO_SCHEMA) from exc


def ping(pool: ConnectionPool) -> bool:
    try:
        with pool.connection(timeout=2) as conn:
            conn.execute("SELECT 1")
        return True
    except Exception:  # noqa: BLE001 - any failure means "not reachable"
        return False


def fetch_all(conn: psycopg.Connection, sql: str, params: Any = None) -> list[dict]:
    return conn.execute(sql, params).fetchall()


def fetch_one(conn: psycopg.Connection, sql: str, params: Any = None) -> dict | None:
    return conn.execute(sql, params).fetchone()


def fetch_df(conn: psycopg.Connection, sql: str, params: Any = None) -> pd.DataFrame:
    """Query result as a DataFrame (columns kept even when there are no rows)."""
    cur = conn.execute(sql, params)
    columns = [c.name for c in cur.description]
    return pd.DataFrame(cur.fetchall(), columns=columns)
