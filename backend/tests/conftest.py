"""Fixtures for the backend tests that need PostgreSQL.

They run against a disposable database whose name ends in ``_test`` (the
``train_test`` one created by ``docker-compose.yml``), given in
``TRAIN_TEST_DSN``, the same variable as the ``train_datos`` tests::

    TRAIN_TEST_DSN=postgresql://train:train@localhost:5432/train_test pytest

Without it those tests are skipped. The schema is recreated once per run and the
layer 2-3 tables are emptied before each test.
"""

from __future__ import annotations

import os
from collections.abc import Iterator

import numpy as np
import pandas as pd
import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import ConnectionPool

from app import REPO_ROOT, auth
from app.agent.limits import DailyLimiter
from app.db import create_pool
from app.main import create_app
from train_datos.simulador import catalogo

SCHEMA_SQL = REPO_ROOT / "train_datos" / "sql" / "schema_postgres.sql"
CATALOG_TABLES = ["grupo_muscular", "musculo", "patron_movimiento", "ejercicio", "ejercicio_musculo"]
DATA_TABLES = [
    "usuario", "medida_corporal", "programa", "programa_ejercicio", "sesion", "serie",
    "rendimiento_ejercicio", "estado_diario", "recomendacion", "cuenta", "token_sesion",
]  # fmt: skip


def plain(value):
    """pandas/numpy value -> what psycopg expects."""
    if value is None or value is pd.NA or value is pd.NaT:
        return None
    if isinstance(value, float | np.floating) and np.isnan(value):
        return None
    if isinstance(value, pd.Timestamp):
        return value.date()
    if isinstance(value, np.generic):
        return value.item()
    return value


def insert_df(conn: psycopg.Connection, table: str, df: pd.DataFrame) -> None:
    columns = list(df.columns)
    rows = [tuple(plain(v) for v in row) for row in df.astype(object).itertuples(index=False)]
    with conn.cursor() as cur:
        cur.executemany(
            f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join(['%s'] * len(columns))})", rows
        )


@pytest.fixture(scope="session")
def test_dsn() -> str:
    dsn = os.getenv("TRAIN_TEST_DSN")
    if not dsn:
        pytest.skip("TRAIN_TEST_DSN not set: tests that need PostgreSQL are skipped")
    dbname = psycopg.conninfo.conninfo_to_dict(dsn).get("dbname", "")
    if not dbname.endswith("_test"):
        pytest.fail(f"TRAIN_TEST_DSN must point to a database whose name ends in _test (got {dbname!r})")
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS " + ", ".join(reversed(CATALOG_TABLES + DATA_TABLES)) + " CASCADE")
        conn.execute(SCHEMA_SQL.read_text(encoding="utf-8"))
        auth.ensure_schema(conn)  # cuenta and token_sesion (T25)
    with psycopg.connect(dsn) as conn:
        for table, df in catalogo.tablas_capa1().items():
            insert_df(conn, table, df)
    return dsn


@pytest.fixture(scope="session")
def pool(test_dsn: str) -> Iterator[ConnectionPool]:
    pool = create_pool(test_dsn)
    pool.open(wait=True)
    yield pool
    pool.close()


@pytest.fixture()
def conn(pool: ConnectionPool) -> Iterator[psycopg.Connection]:
    with pool.connection() as conn:
        conn.execute("TRUNCATE " + ", ".join(DATA_TABLES) + " RESTART IDENTITY CASCADE")
        conn.commit()
        yield conn


@pytest.fixture()
def db_client(pool: ConnectionPool, conn: psycopg.Connection) -> Iterator[TestClient]:
    """Client of the real backend (app.main) on an empty test database (catalog only)."""
    app = create_app()
    app.state.pool = pool
    app.state.engine = None  # no AI engine unless a test installs one (tests/test_recommendations.py)
    app.state.llm = None  # no LLM (chat answers no_api_key) unless a test installs one (tests/test_chat.py)
    app.state.chat_limiter = DailyLimiter(30)
    with TestClient(app) as client:
        yield client
