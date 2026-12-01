"""AI engine in the backend (T14): the three models of ``ml/`` on PostgreSQL data.

The inputs are built with the **same functions** used for training
(``ml.features.build_load_features``, ``build_day_features`` and
``build_history_features``, and ``simulador.derivados.calcular_estado_diario``):
this module only reads one user's layer 1-2 rows into DataFrames with the column
names and types of the Parquet files, and adds a row for "today" with the
questionnaire the app sends. ``tests/test_predictor.py`` checks that the variables
match the ones ``ml.features`` computes from the Parquet files for the same user.

Only data from days **before** the requested date is used (plus that day's
questionnaire, answered before training), so a recommendation for a past date
sees what the user had at the start of that day, as in training.
"""

from __future__ import annotations

import datetime as dt
import logging
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import psycopg

from app.db import fetch_df
from app.derived import _dates, _floats, _series
from ml.day_models import load_fatigue_regressor, load_status_classifier, predict_day
from ml.features import (
    DAY_TARGET,
    FATIGUE_TARGET,
    LOAD_TARGET,
    QUESTIONNAIRE_COLUMNS,
    build_day_features,
    build_load_features,
)
from ml.models import DayPrediction, DayStatusClassifier, FatigueRegressor, LoadRegressor
from ml.train import SUPPORTED_LOAD_TYPES, load_load_regressor, recommend_load
from train_datos.simulador.derivados import TIPOS_EFECTIVA, calcular_estado_diario

log = logging.getLogger(__name__)

ARTIFACTS = {
    "load": "load_regressor.joblib",
    "status": "status_classifier.joblib",
    "fatigue": "fatigue_regressor.joblib",
}
ALGORITHM_CODES = {"random_forest": "rf", "hist_gradient_boosting": "hgb"}
TODAY_SESSION_ID = -1  # the session about to start; real ids are positive

# JSON questionnaire fields (contract) -> columns of `sesion` (and of the Parquet files)
QUESTIONNAIRE_FIELDS = {
    "sleep": "sueno",
    "body": "cuerpo",
    "energy": "energia",
    "extra_activity": "actividad_extra",
    "pain": "dolor",
}


class EngineNotLoaded(RuntimeError):
    """The model artifacts are missing or cannot be loaded."""


@dataclass(frozen=True)
class Engine:
    load: LoadRegressor
    status: DayStatusClassifier
    fatigue: FatigueRegressor
    version: str


def load_engine(models_dir: Path) -> Engine:
    """Load the three artifacts trained with ``python -m ml.train``."""
    paths = {name: models_dir / file for name, file in ARTIFACTS.items()}
    missing = [str(p) for p in paths.values() if not p.is_file()]
    if missing:
        raise EngineNotLoaded(f"Faltan artefactos del Motor de IA: {', '.join(missing)}")
    try:
        load = load_load_regressor(paths["load"])
        status = load_status_classifier(paths["status"])
        fatigue = load_fatigue_regressor(paths["fatigue"])
    except Exception as exc:  # noqa: BLE001 - incompatible pickle, sklearn version...
        raise EngineNotLoaded(f"No se pudieron cargar los modelos de {models_dir}: {exc}") from exc
    for model in (load, status, fatigue):
        _single_thread(model.estimator)
    trained = max(p.stat().st_mtime for p in paths.values())
    codes = "+".join(ALGORITHM_CODES.get(m.algorithm, m.algorithm) for m in (load, status, fatigue))
    version = f"{dt.datetime.fromtimestamp(trained, dt.UTC):%Y.%m.%d}-{codes}"
    return Engine(load=load, status=status, fatigue=fatigue, version=version)


def _single_thread(estimator) -> None:
    """One row per call: a Random Forest's thread pool (``n_jobs=-1``) costs more than the
    prediction itself (~80 ms vs ~10 ms per call). Same predictions."""
    steps = getattr(estimator, "steps", [(None, estimator)])
    for _, step in steps:
        if hasattr(step, "n_jobs"):
            step.n_jobs = 1


# ---------------------------------------------------------------------------
# One user's data as the Parquet tables
# ---------------------------------------------------------------------------


@dataclass
class UserData:
    user_id: int
    date: pd.Timestamp
    users: pd.DataFrame
    sessions: pd.DataFrame  # earlier sessions + today's (TODAY_SESSION_ID) with the questionnaire
    series: pd.DataFrame
    performance: pd.DataFrame
    daily_state: pd.DataFrame  # estado_diario with vol_<muscle> columns, up to `date`
    exercises: pd.DataFrame
    exercise_muscles: pd.DataFrame
    program_exercises: pd.DataFrame
    body_weight_kg: float | None


def _timestamp(date: dt.date) -> pd.Timestamp:
    return pd.Timestamp(date).as_unit("s")


def read_user_data(
    conn: psycopg.Connection,
    user_id: int,
    date: dt.date,
    program_id: int,
    program_day: int,
    questionnaire: dict[str, float | None],
) -> UserData:
    """Layers 1-2 of one user before ``date``, plus today's session with ``questionnaire``
    (column names of ``sesion``; ``None`` for unanswered)."""
    params = {"uid": user_id, "date": date}
    users = fetch_df(
        conn,
        "SELECT id, sexo, nivel, objetivo, dias_semana, fecha_alta FROM usuario WHERE id = %(uid)s",
        params,
    )
    sessions = fetch_df(
        conn,
        f"""
        SELECT id, usuario_id, programa_id, dia_programa, fecha, duracion_min, dureza_sesion,
               {", ".join(QUESTIONNAIRE_COLUMNS)}
        FROM sesion WHERE usuario_id = %(uid)s AND fecha < %(date)s ORDER BY fecha, id
        """,
        params,
    )
    today = pd.DataFrame(
        [
            {
                "id": TODAY_SESSION_ID,
                "usuario_id": user_id,
                "programa_id": program_id,
                "dia_programa": program_day,
                "fecha": date,
                "duracion_min": None,
                "dureza_sesion": None,
                **{c: questionnaire.get(c) for c in QUESTIONNAIRE_COLUMNS},
            }
        ],
        columns=sessions.columns,
    )
    sessions = pd.concat([sessions.astype(object), today.astype(object)], ignore_index=True)
    sessions = _floats(_dates(sessions), "duracion_min", "dureza_sesion", *QUESTIONNAIRE_COLUMNS)
    for column in ("id", "usuario_id"):
        sessions[column] = sessions[column].astype("int64")
    for column in ("programa_id", "dia_programa"):
        sessions[column] = pd.to_numeric(sessions[column]).astype("float64")

    series = _series(conn, "s.usuario_id = %(uid)s AND s.fecha < %(date)s", params)
    performance = _floats(
        _dates(
            fetch_df(
                conn,
                """
                SELECT usuario_id, sesion_id, ejercicio_id, fecha, carga_efectiva_top, reps_top,
                       rpe_top, e1rm, volumen_kg, series_efectivas, reps_fallidas
                FROM rendimiento_ejercicio WHERE usuario_id = %(uid)s AND fecha < %(date)s
                """,
                params,
            )
        ),
        "carga_efectiva_top", "reps_top", "rpe_top", "e1rm", "volumen_kg", "reps_fallidas",
    )  # fmt: skip
    exercises = _floats(
        fetch_df(
            conn,
            """
            SELECT id, patron_id, mecanica, tipo_carga, incremento_kg, factor_fatiga
            FROM ejercicio ORDER BY id
            """,
        ),
        "incremento_kg", "factor_fatiga",
    )  # fmt: skip
    exercise_muscles = _floats(
        fetch_df(conn, "SELECT ejercicio_id, musculo_id, factor FROM ejercicio_musculo"), "factor"
    )
    muscles = fetch_df(conn, "SELECT id, nombre FROM musculo ORDER BY id")
    program_exercises = _floats(
        fetch_df(
            conn,
            """
            SELECT programa_id, dia, ejercicio_id, series_obj, reps_obj, rpe_obj
            FROM programa_ejercicio WHERE programa_id = %(pid)s
            """,
            {"pid": program_id},
        ),
        "series_obj", "reps_obj", "rpe_obj",
    )  # fmt: skip
    weight = conn.execute(
        """
        SELECT peso_kg::float8 AS peso_kg FROM medida_corporal WHERE usuario_id = %(uid)s
        ORDER BY (fecha <= %(date)s) DESC, fecha DESC, id DESC LIMIT 1
        """,
        params,
    ).fetchone()

    return UserData(
        user_id=user_id,
        date=_timestamp(date),
        users=users,
        sessions=sessions,
        series=series,
        performance=performance,
        daily_state=_daily_state(sessions, series, exercise_muscles, muscles, users, user_id, date),
        exercises=exercises,
        exercise_muscles=exercise_muscles,
        program_exercises=program_exercises,
        body_weight_kg=None if weight is None else weight["peso_kg"],
    )


def _daily_state(
    sessions: pd.DataFrame,
    series: pd.DataFrame,
    exercise_muscles: pd.DataFrame,
    muscles: pd.DataFrame,
    users: pd.DataFrame,
    user_id: int,
    date: dt.date,
) -> pd.DataFrame:
    """``estado_diario`` up to ``date`` with ``calcular_estado_diario``, as ``generar.py``
    computes it (``vol_<muscle>`` columns instead of the JSONB of the database)."""
    past = sessions[sessions["id"] != TODAY_SESSION_ID]
    first = min([users["fecha_alta"].iloc[0], *past["fecha"].dt.date.head(1), date])
    index = pd.Index([user_id], name="usuario_id")
    since = pd.Series(pd.to_datetime([first]), index=index)
    until = pd.Series(pd.to_datetime([date]), index=index)
    return calcular_estado_diario(past, series, exercise_muscles, muscles, since, until)


# ---------------------------------------------------------------------------
# Model inputs
# ---------------------------------------------------------------------------


def last_performance(data: UserData) -> pd.DataFrame:
    """Last ``rendimiento_ejercicio`` row of each exercise (before the date)."""
    perf = data.performance.sort_values(["ejercicio_id", "fecha", "sesion_id"])
    return perf.groupby("ejercicio_id").tail(1).set_index("ejercicio_id")


def load_features(data: UserData, exercise_ids: list[int]) -> pd.DataFrame:
    """One row per exercise with history, from ``build_load_features`` (index: exercise id).

    The function expects a label per exercise session; today's has a dummy target and
    an empty performance row, so the lags are the last real sessions.
    """
    last = last_performance(data)
    ids = [i for i in exercise_ids if i in last.index]
    if not ids:
        return pd.DataFrame()
    labels = pd.DataFrame(
        {
            "usuario_id": data.user_id,
            "sesion_id": TODAY_SESSION_ID,
            "ejercicio_id": ids,
            "fecha": data.date,
            LOAD_TARGET: 0.0,
            "carga_efectiva_anterior": last.loc[ids, "carga_efectiva_top"].to_numpy(dtype="float64"),
        }
    )
    today_rows = labels[["usuario_id", "sesion_id", "ejercicio_id", "fecha"]]
    performance = pd.concat([data.performance, today_rows], ignore_index=True)
    features = build_load_features(
        labels,
        performance,
        data.sessions,
        data.daily_state,
        data.users,
        data.exercises,
        data.program_exercises,
    )
    return features.set_index("ejercicio_id")


def day_features(data: UserData, feature_columns: tuple[str, ...]) -> pd.DataFrame:
    """The day's row from ``build_day_features`` (state at the start of the day)."""
    labels = pd.DataFrame(
        {"usuario_id": [data.user_id], "fecha": [data.date], DAY_TARGET: ["entrenar"], FATIGUE_TARGET: [0.0]}
    )
    row = build_day_features(
        labels,
        data.daily_state,
        data.sessions,
        data.users,
        data.series,
        data.exercises,
        data.exercise_muscles,
    )
    for column in feature_columns:  # a muscle without volume in the whole grid
        if column.startswith("vol_") and column not in row:
            row[column] = 0.0
    return row


# ---------------------------------------------------------------------------
# Predictions
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PlannedExercise:
    exercise_id: int
    load_type: str
    in_load_model: bool
    increment_kg: float
    lower_body: bool

    @property
    def modeled(self) -> bool:
        """The load model suggests a load for it (``in_load_model`` and a supported type)."""
        return self.in_load_model and self.load_type in SUPPORTED_LOAD_TYPES


@dataclass(frozen=True)
class LoadResult:
    last_date: dt.date | None = None
    last_effective_kg: float | None = None
    last_load_kg: float | None = None  # in the field the user logs (load_kg or added_kg)
    change_kg: float | None = None
    suggested_load_kg: float | None = None
    capped: bool = False


def predict_status(engine: Engine, data: UserData) -> tuple[DayPrediction, pd.Series]:
    """Status and fatigue, plus the row of day variables (used by the explanation)."""
    columns = tuple(dict.fromkeys((*engine.status.feature_columns, *engine.fatigue.feature_columns)))
    row = day_features(data, columns)
    return predict_day(engine.status, engine.fatigue, row), row.iloc[0]


def predict_loads(engine: Engine, data: UserData, planned: list[PlannedExercise]) -> dict[int, LoadResult]:
    """Change of effective load for each modeled exercise, rounded and capped by ``recommend_load``."""
    last = last_performance(data)
    modeled = [p.exercise_id for p in planned if p.modeled]
    features = load_features(data, modeled)
    results: dict[int, LoadResult] = {}
    for p in planned:
        if not p.modeled or p.exercise_id not in last.index:
            results[p.exercise_id] = LoadResult()
            continue
        previous = last.loc[p.exercise_id]
        effective = _finite(previous["carga_efectiva_top"])
        base = LoadResult(
            last_date=previous["fecha"].date(),
            last_effective_kg=effective,
            last_load_kg=_logged_load(data, p, int(previous["sesion_id"]), effective),
        )
        if p.exercise_id not in features.index or base.last_effective_kg is None:
            results[p.exercise_id] = base
            continue
        if p.load_type == "corporal_lastre" and data.body_weight_kg is None:
            results[p.exercise_id] = base
            continue
        rec = recommend_load(
            engine.load,
            features.loc[[p.exercise_id]],
            previous_effective_load_kg=base.last_effective_kg,
            increment_kg=p.increment_kg,
            lower_body=p.lower_body,
            load_type=p.load_type,  # type: ignore[arg-type]
            current_body_weight_kg=data.body_weight_kg,
        )
        results[p.exercise_id] = LoadResult(
            last_date=base.last_date,
            last_effective_kg=base.last_effective_kg,
            last_load_kg=base.last_load_kg,
            change_kg=round(rec.change_kg, 2),
            suggested_load_kg=round(rec.suggested_load_kg, 2),
            capped=rec.capped,
        )
    return results


def _logged_load(
    data: UserData, p: PlannedExercise, session_id: int, effective: float | None
) -> float | None:
    """Top load in the field the user logs: ``load_kg`` (= effective load) or, for weighted
    pull-ups, the heaviest ``added_kg`` of the working sets of that session."""
    if p.load_type == "externa":
        return effective
    if p.load_type != "corporal_lastre":
        return None
    sets = data.series[
        (data.series["sesion_id"] == session_id)
        & (data.series["ejercicio_id"] == p.exercise_id)
        & data.series["tipo"].isin(TIPOS_EFECTIVA)
    ]
    return _finite(sets["lastre_kg"].fillna(0.0).max()) if len(sets) else None


def _finite(value) -> float | None:
    if value is None or pd.isna(value):
        return None
    value = float(value)
    return value if math.isfinite(value) else None


def as_float(value) -> float | None:
    """Model inputs to plain floats (``None`` for missing) for the explanation."""
    if value is None or value is pd.NA:
        return None
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return None if np.isnan(value) else value
