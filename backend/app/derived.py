"""Layer 3 (``rendimiento_ejercicio`` and ``estado_diario``) for app data.

The rows are computed with the same functions the simulator and the AI engine
use (``train_datos/simulador/derivados.py``), so the models see the same
variables in training and in production. This module only reads layer 2 from
PostgreSQL into DataFrames with the column types those functions expect, and
writes the result back.
"""

from __future__ import annotations

import datetime as dt
import json

import numpy as np
import pandas as pd
import psycopg

from app.db import fetch_df
from train_datos.simulador.derivados import calcular_estado_diario, calcular_rendimiento

PERFORMANCE_COLUMNS = [
    "usuario_id", "sesion_id", "ejercicio_id", "fecha", "carga_efectiva_top", "reps_top", "rpe_top",
    "e1rm", "volumen_kg", "series_efectivas", "reps_fallidas",
]  # fmt: skip
DAILY_COLUMNS = [
    "usuario_id", "fecha", "carga_sesion", "carga_aguda_7d", "carga_cronica_28d", "acwr",
    "volumen_por_musculo", "dias_desde_ultima", "sesiones_consecutivas",
]  # fmt: skip

# NUMERIC columns are cast to float8 so pandas gets floats, not Decimal objects.
_SERIES_SQL = """
    SELECT se.id, se.sesion_id, se.ejercicio_id, se.orden_ejercicio, se.num_serie, se.tipo,
           se.reps_obj, se.reps, se.carga_kg, se.lastre_kg, se.asistencia_kg, se.rpe::float8 AS rpe
    FROM serie se JOIN sesion s ON s.id = se.sesion_id
"""
_SESSIONS_SQL = """
    SELECT id, usuario_id, fecha, duracion_min, dureza_sesion, actividad_extra FROM sesion
"""


def _dates(df: pd.DataFrame, column: str = "fecha") -> pd.DataFrame:
    """``datetime64[s]``, the date type the simulator writes (``salida.ordinal_a_fecha``)."""
    df[column] = pd.to_datetime(df[column]).astype("datetime64[s]")
    return df


def _floats(df: pd.DataFrame, *columns: str) -> pd.DataFrame:
    for c in columns:
        df[c] = pd.to_numeric(df[c], errors="coerce").astype("float64")
    return df


def _catalog(conn: psycopg.Connection) -> dict[str, pd.DataFrame]:
    return {
        "ejercicio": fetch_df(conn, "SELECT id, tipo_carga FROM ejercicio ORDER BY id"),
        "ejercicio_musculo": _floats(
            fetch_df(conn, "SELECT ejercicio_id, musculo_id, factor FROM ejercicio_musculo"), "factor"
        ),
        "musculo": fetch_df(conn, "SELECT id, nombre FROM musculo ORDER BY id"),
    }


def _series(conn: psycopg.Connection, where: str, params: dict) -> pd.DataFrame:
    df = fetch_df(conn, f"{_SERIES_SQL} WHERE {where}", params)
    return _floats(df, "reps_obj", "reps", "carga_kg", "lastre_kg", "asistencia_kg", "rpe")


def _sessions(conn: psycopg.Connection, where: str, params: dict) -> pd.DataFrame:
    df = fetch_df(conn, f"{_SESSIONS_SQL} WHERE {where}", params)
    return _floats(_dates(df), "duracion_min", "dureza_sesion", "actividad_extra")


def _rows(df: pd.DataFrame, columns: list[str]) -> list[tuple]:
    """DataFrame rows as plain Python values (``None`` for missing), ready for psycopg."""
    out = df[columns].astype(object).where(df[columns].notna(), None)
    rows = []
    for row in out.itertuples(index=False):
        rows.append(tuple(v.date() if isinstance(v, pd.Timestamp) else _plain(v) for v in row))
    return rows


def _plain(value):
    if isinstance(value, np.generic):
        return value.item()
    return value


def update_performance(conn: psycopg.Connection, session_id: int) -> int:
    """Recompute ``rendimiento_ejercicio`` for one session. Returns the number of rows."""
    params = {"sid": session_id}
    sessions = _sessions(conn, "id = %(sid)s", params)
    if sessions.empty:
        return 0
    user_id = int(sessions["usuario_id"].iloc[0])
    series = _series(conn, "se.sesion_id = %(sid)s", params)
    weights = _floats(
        _dates(fetch_df(conn, "SELECT usuario_id, fecha, peso_kg FROM medida_corporal "
                              "WHERE usuario_id = %(uid)s", {"uid": user_id})),
        "peso_kg",
    )  # fmt: skip
    perf = calcular_rendimiento(series, sessions, weights, _catalog(conn)["ejercicio"])

    conn.execute("DELETE FROM rendimiento_ejercicio WHERE sesion_id = %(sid)s", params)
    rows = _rows(perf, PERFORMANCE_COLUMNS)
    if rows:
        with conn.cursor() as cur:
            cur.executemany(
                f"INSERT INTO rendimiento_ejercicio ({', '.join(PERFORMANCE_COLUMNS)}) "
                f"VALUES ({', '.join(['%s'] * len(PERFORMANCE_COLUMNS))})",
                rows,
            )
    return len(rows)


def _muscle_volume_json(daily: pd.DataFrame) -> list[str]:
    """``vol_<muscle>`` columns to the JSONB ``volumen_por_musculo``, as ``cargar_postgres.py``
    stores them: rounded to 2 decimals and only muscles with volume."""
    columns = [c for c in daily.columns if c.startswith("vol_")]
    names = [c[4:] for c in columns]
    values = daily[columns].astype("float64").round(2).to_numpy()
    return [json.dumps({n: float(v) for n, v in zip(names, row, strict=True) if v > 0}) for row in values]


def update_daily_state(conn: psycopg.Connection, user_id: int, until: dt.date | None = None) -> int:
    """Recompute the whole ``estado_diario`` of one user.

    The rolling windows (7 and 28 days, days since the last session, streaks) depend on
    all the previous days, so the user's grid is rebuilt from the signup date. The grid
    ends at the latest of: the last day already stored, ``until`` and the day after the
    last session (each row is the state at the *start* of the day, with data up to the
    day before, so a session on day D first shows up in the row of D + 1).
    """
    params = {"uid": user_id}
    bounds = conn.execute(
        """
        SELECT u.fecha_alta,
               (SELECT min(fecha) FROM sesion WHERE usuario_id = u.id) AS first_session,
               (SELECT max(fecha) FROM sesion WHERE usuario_id = u.id) AS last_session,
               (SELECT max(fecha) FROM estado_diario WHERE usuario_id = u.id) AS last_state
        FROM usuario u WHERE u.id = %(uid)s
        """,
        params,
    ).fetchone()
    if bounds is None:
        return 0
    start = min(d for d in (bounds["fecha_alta"], bounds["first_session"]) if d is not None)
    ends = [bounds["last_state"], until]
    if bounds["last_session"] is not None:
        ends.append(bounds["last_session"] + dt.timedelta(days=1))
    ends = [d for d in ends if d is not None]
    if not ends:
        return 0
    end = max(max(ends), start)

    sessions = _sessions(conn, "usuario_id = %(uid)s", params)
    series = _series(conn, "s.usuario_id = %(uid)s", params)
    catalog = _catalog(conn)
    index = pd.Index([user_id], name="usuario_id")
    since = pd.Series(pd.to_datetime([start]), index=index)
    until_ = pd.Series(pd.to_datetime([end]), index=index)
    daily = calcular_estado_diario(
        sessions, series, catalog["ejercicio_musculo"], catalog["musculo"], since, until_
    )
    daily["volumen_por_musculo"] = _muscle_volume_json(daily)

    conn.execute("DELETE FROM estado_diario WHERE usuario_id = %(uid)s", params)
    rows = _rows(daily, DAILY_COLUMNS)
    with conn.cursor() as cur:
        with cur.copy(f"COPY estado_diario ({', '.join(DAILY_COLUMNS)}) FROM STDIN") as copy:
            for row in rows:
                copy.write_row(row)
    return len(rows)


def update_after_session(conn: psycopg.Connection, session_id: int, user_id: int) -> None:
    """Layer 3 after saving a session (same transaction as the session)."""
    update_performance(conn, session_id)
    update_daily_state(conn, user_id)
