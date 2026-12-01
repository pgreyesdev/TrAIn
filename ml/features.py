"""Feature engineering for the TrAIn training datasets.

The input tables are the Parquet files produced by ``train_datos/generar.py``.
Labels stay in the returned datasets, while feature matrices are selected
explicitly so identifiers and targets cannot accidentally enter a model.
"""

from __future__ import annotations

import argparse
from collections.abc import Collection
from itertools import pairwise
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.signal import lfilter

from train_datos.simulador.derivados import TIPOS_EFECTIVA
from train_datos.simulador.formulas import pct_1rm
from train_datos.simulador.salida import ficheros, leer

# ---------------------------------------------------------------------------
# Feature configuration
# ---------------------------------------------------------------------------

# Inputs for the load-change regressor; identifiers and labels are excluded.
LOAD_FEATURE_COLUMNS = [
    "carga_efectiva_anterior",
    "reps_top_ant",
    "rpe_top_ant",
    "e1rm_ant",
    "reps_fallidas_ant",
    "tendencia_e1rm",
    "dias_mismo_ej",
    "n_previas",
    "reps_obj",
    "rpe_obj",
    "series_obj",
    "sueno",
    "cuerpo",
    "energia",
    "actividad_extra",
    "dolor",
    "carga_aguda_7d",
    "carga_cronica_28d",
    "acwr",
    "dias_desde_ultima",
    "sesiones_consecutivas",
    "sexo",
    "nivel",
    "objetivo",
    "patron_id",
    "mecanica",
    "incremento_kg",
    "sugerencia_formula",
]

# Shared predictors for daily-status classification and fatigue regression.
DAY_BASE_FEATURE_COLUMNS = [
    "carga_aguda_7d",
    "carga_cronica_28d",
    "acwr",
    "dias_desde_ultima",
    "sesiones_consecutivas",
    "sueno",
    "cuerpo",
    "energia",
    "actividad_extra",
    "dolor",
    "sexo",
    "nivel",
    "objetivo",
    "dias_semana",
]

# Source Parquet tables required by each training task.
LOAD_TABLES = (
    "etiquetas_carga",
    "rendimiento_ejercicio",
    "sesion",
    "estado_diario",
    "usuario",
    "ejercicio",
    "programa_ejercicio",
)
DAY_TABLES = (
    "etiquetas_dia",
    "estado_diario",
    "sesion",
    "usuario",
    "serie",
    "ejercicio",
    "ejercicio_musculo",
)

# Accumulated-fatigue history (T12). Fatigue is never recorded by the app, so it
# is estimated from what is: effective series (RPE-weighted, scaled by each
# exercise's ``factor_fatiga``) decayed exponentially day by day, as in an
# acute-load EWMA, plus the other sport declared in the questionnaire.
HISTORY_FEATURE_COLUMNS = [
    "fatiga_series_ewm",
    "fatiga_muscular_max_ewm",
    "deporte_ewm",
    "fatiga_estimada",
    "sueno_medio_previo",
    "energia_media_previa",
    "tasa_deporte_previa",
]
SYSTEMIC_TAU_DAYS = 4.5  # systemic fatigue: about a week to clear
LOCAL_TAU_DAYS = 1.8  # local (per-muscle) soreness: two or three days
LOCAL_LOAD_PER_SERIES = 3.0
# Load units for the questionnaire's other sport: 1 = light, 2 = hard.
SPORT_LOAD = {0: 0.0, 1: 3.0, 2: 7.0}
# Accumulated load that maps to an estimated fatigue of 50 / 100.
FATIGUE_HALF_LOAD = 20.0
DEFAULT_EFFORT = 0.7  # series without a recorded RPE
QUESTIONNAIRE_COLUMNS = ["sueno", "cuerpo", "energia", "actividad_extra", "dolor"]

# Supervised targets stored in the corresponding label tables.
LOAD_TARGET = "cambio_kg"
DAY_TARGET = "clase_estado"
FATIGUE_TARGET = "fatiga"


# ---------------------------------------------------------------------------
# Dataset construction
# ---------------------------------------------------------------------------


# Large tables are read with only the columns the features use.
TABLE_COLUMNS = {"serie": ["sesion_id", "ejercicio_id", "tipo", "rpe"]}


def _read_table(base: Path, name: str) -> pd.DataFrame:
    columns = TABLE_COLUMNS.get(name)
    paths = ficheros(base, name)
    if columns is None or not paths or any(p.suffix != ".parquet" for p in paths):
        table = leer(base, name)
        return table if columns is None else table[columns]
    return pd.concat(
        [pd.read_parquet(path, columns=columns) for path in paths], ignore_index=True
    )


def _read_tables(
    data_dir: str | Path, names: Collection[str]
) -> dict[str, pd.DataFrame]:
    base = Path(data_dir)
    return {name: _read_table(base, name) for name in names}


def validate_columns(
    dataset: pd.DataFrame,
    required: Collection[str],
    *,
    context: str,
) -> None:
    """Fail with a clear error if a source table lacks a required column."""
    missing = sorted(set(required).difference(dataset.columns))
    if missing:
        raise ValueError(f"{context}: faltan columnas necesarias: {', '.join(missing)}")


def build_load_features(
    labels: pd.DataFrame,
    performance: pd.DataFrame,
    sessions: pd.DataFrame,
    daily_state: pd.DataFrame,
    users: pd.DataFrame,
    exercises: pd.DataFrame,
    program_exercises: pd.DataFrame,
) -> pd.DataFrame:
    """Build one row per labeled exercise session, using only prior performance."""
    validate_columns(
        labels,
        [
            "usuario_id",
            "sesion_id",
            "ejercicio_id",
            "fecha",
            LOAD_TARGET,
            "carga_efectiva_anterior",
        ],
        context="etiquetas_carga",
    )
    validate_columns(
        performance,
        [
            "usuario_id",
            "sesion_id",
            "ejercicio_id",
            "fecha",
            "carga_efectiva_top",
            "reps_top",
            "rpe_top",
            "e1rm",
            "reps_fallidas",
        ],
        context="rendimiento_ejercicio",
    )
    validate_columns(
        sessions,
        [
            "id",
            "usuario_id",
            "fecha",
            "programa_id",
            "dia_programa",
            *QUESTIONNAIRE_COLUMNS,
        ],
        context="sesion",
    )
    validate_columns(
        daily_state,
        [
            "usuario_id",
            "fecha",
            "carga_aguda_7d",
            "carga_cronica_28d",
            "acwr",
            "dias_desde_ultima",
            "sesiones_consecutivas",
        ],
        context="estado_diario",
    )
    validate_columns(users, ["id", "sexo", "nivel", "objetivo"], context="usuario")
    validate_columns(
        exercises,
        ["id", "patron_id", "mecanica", "incremento_kg", "tipo_carga"],
        context="ejercicio",
    )
    validate_columns(
        program_exercises,
        ["programa_id", "dia", "ejercicio_id", "reps_obj", "rpe_obj", "series_obj"],
        context="programa_ejercicio",
    )

    # 1. Create per-exercise lags; session ID breaks ties when dates are equal.
    history = performance.sort_values(
        ["usuario_id", "ejercicio_id", "fecha", "sesion_id"]
    ).copy()
    groups = history.groupby(["usuario_id", "ejercicio_id"], sort=False)
    history["n_previas"] = groups.cumcount()
    for column in (
        "carga_efectiva_top",
        "reps_top",
        "rpe_top",
        "e1rm",
        "reps_fallidas",
        "fecha",
    ):
        history[f"{column}_ant"] = groups[column].shift(1)
    history["e1rm_ant3"] = groups["e1rm"].shift(3)
    history["tendencia_e1rm"] = (history["e1rm_ant"] - history["e1rm_ant3"]) / history[
        "e1rm_ant3"
    ]
    history["dias_mismo_ej"] = (history["fecha"] - history["fecha_ant"]).dt.days

    # 2. Join each label to its lagged history and the questionnaire for that session.
    history_columns = [
        "sesion_id",
        "ejercicio_id",
        "n_previas",
        "carga_efectiva_top_ant",
        "reps_top_ant",
        "rpe_top_ant",
        "e1rm_ant",
        "reps_fallidas_ant",
        "tendencia_e1rm",
        "dias_mismo_ej",
    ]
    dataset = labels.merge(
        history[history_columns],
        on=["sesion_id", "ejercicio_id"],
        how="left",
        validate="one_to_one",
    )
    session_columns = [
        "id",
        "usuario_id",
        "fecha",
        "programa_id",
        "dia_programa",
        *QUESTIONNAIRE_COLUMNS,
    ]
    dataset = dataset.merge(
        sessions[session_columns].rename(columns={"id": "sesion_id"}),
        on=["sesion_id", "usuario_id", "fecha"],
        how="left",
        validate="many_to_one",
    )

    # 3. Add planned sets/reps/RPE, recent workload, and user/exercise descriptors.
    prescription = (
        program_exercises[
            ["programa_id", "dia", "ejercicio_id", "reps_obj", "rpe_obj", "series_obj"]
        ]
        .rename(columns={"dia": "dia_programa"})
        .drop_duplicates(["programa_id", "dia_programa", "ejercicio_id"])
    )
    dataset = dataset.merge(
        prescription,
        on=["programa_id", "dia_programa", "ejercicio_id"],
        how="left",
        validate="many_to_one",
    )
    state_columns = [
        "usuario_id",
        "fecha",
        "carga_aguda_7d",
        "carga_cronica_28d",
        "acwr",
        "dias_desde_ultima",
        "sesiones_consecutivas",
    ]
    dataset = dataset.merge(
        daily_state[state_columns],
        on=["usuario_id", "fecha"],
        how="left",
        validate="many_to_one",
    )
    dataset = dataset.merge(
        users[["id", "sexo", "nivel", "objetivo"]].rename(columns={"id": "usuario_id"}),
        on="usuario_id",
        how="left",
        validate="many_to_one",
    )
    dataset = dataset.merge(
        exercises[
            ["id", "patron_id", "mecanica", "incremento_kg", "tipo_carga"]
        ].rename(columns={"id": "ejercicio_id"}),
        on="ejercicio_id",
        how="left",
        validate="many_to_one",
    )

    # 4. Add a formula baseline using the previous e1RM and this exercise's prescription.
    target_reps = pd.to_numeric(dataset["reps_obj"], errors="coerce")
    target_rpe = pd.to_numeric(dataset["rpe_obj"], errors="coerce")
    dataset["sugerencia_formula"] = (
        dataset["e1rm_ant"] * pct_1rm(target_reps, target_rpe)
        - dataset["carga_efectiva_anterior"]
    )

    # 5. Keep modeled load types and rows with both a target and usable prior history.
    return dataset.loc[
        dataset["tipo_carga"].isin(["externa", "corporal_lastre"])
    ].dropna(subset=[LOAD_TARGET, "e1rm_ant"])


def build_day_features(
    labels: pd.DataFrame,
    daily_state: pd.DataFrame,
    sessions: pd.DataFrame,
    users: pd.DataFrame,
    series: pd.DataFrame,
    exercises: pd.DataFrame,
    exercise_muscles: pd.DataFrame,
) -> pd.DataFrame:
    """Build one row per day without using that day's recorded session load."""
    validate_columns(
        labels,
        ["usuario_id", "fecha", DAY_TARGET, FATIGUE_TARGET],
        context="etiquetas_dia",
    )
    validate_columns(
        daily_state,
        [
            "usuario_id",
            "fecha",
            "carga_aguda_7d",
            "carga_cronica_28d",
            "acwr",
            "dias_desde_ultima",
            "sesiones_consecutivas",
        ],
        context="estado_diario",
    )
    validate_columns(
        sessions,
        ["id", "usuario_id", "fecha", *QUESTIONNAIRE_COLUMNS],
        context="sesion",
    )
    validate_columns(
        users,
        ["id", "sexo", "nivel", "objetivo", "dias_semana"],
        context="usuario",
    )

    # 1. Exclude same-day session load: the prediction describes the start of the day.
    state_features = daily_state.drop(columns=["carga_sesion"], errors="ignore")
    dataset = labels.merge(
        state_features,
        on=["usuario_id", "fecha"],
        how="left",
        validate="one_to_one",
        suffixes=("", "_estado"),
    )

    # 2. Use the first session's questionnaire when a user has multiple sessions that day.
    questionnaires = sessions.sort_values(
        ["usuario_id", "fecha", "id"]
    ).drop_duplicates(["usuario_id", "fecha"], keep="first")[
        ["usuario_id", "fecha", *QUESTIONNAIRE_COLUMNS]
    ]
    dataset = dataset.merge(
        questionnaires,
        on=["usuario_id", "fecha"],
        how="left",
        validate="one_to_one",
        suffixes=("", "_cuestionario"),
    )

    # 3. Add stable user descriptors after joining the pre-day state and questionnaire.
    dataset = dataset.merge(
        users[["id", "sexo", "nivel", "objetivo", "dias_semana"]].rename(
            columns={"id": "usuario_id"}
        ),
        on="usuario_id",
        how="left",
        validate="many_to_one",
    )

    # 4. Accumulated fatigue and questionnaire habits from earlier days (T12).
    history = build_history_features(
        dataset[["usuario_id", "fecha"]], sessions, series, exercises, exercise_muscles
    )
    for column in HISTORY_FEATURE_COLUMNS:
        dataset[column] = history[column].to_numpy()
    return dataset


def _as_float(values: pd.Series) -> pd.Series:
    """Numeric float64 copy of a (possibly nullable) column, with NaN for missing."""
    numeric = pd.to_numeric(values, errors="coerce")
    return pd.Series(
        numeric.to_numpy(dtype="float64", na_value=np.nan), index=values.index
    )


def _decayed_before(
    values: np.ndarray, users: np.ndarray, tau_days: float
) -> np.ndarray:
    """Exponentially decayed sum of each user's daily ``values`` before each day.

    ``values`` has one row per user and consecutive day (users contiguous). The
    result on day ``d`` is ``sum(values[d - k] * exp(-k / tau))`` for ``k >= 1``:
    each day's load counts from the next morning and fades every night.
    """
    decay = float(np.exp(-1.0 / tau_days))
    out = np.zeros_like(values, dtype="float64")
    boundaries = np.flatnonzero(np.r_[True, users[1:] != users[:-1], True])
    for start, end in pairwise(boundaries):
        block = values[start:end]
        shifted = np.vstack([np.zeros((1, block.shape[1])), block[:-1]])
        out[start:end] = lfilter([decay], [1.0, -decay], shifted, axis=0)
    return out


def build_history_features(
    days: pd.DataFrame,
    sessions: pd.DataFrame,
    series: pd.DataFrame,
    exercises: pd.DataFrame,
    exercise_muscles: pd.DataFrame,
) -> pd.DataFrame:
    """Estimate accumulated fatigue and questionnaire habits at the start of each day.

    ``days`` holds the ``usuario_id``/``fecha`` pairs to describe. Only data from
    earlier days is used, except the other sport declared in that day's own
    questionnaire, which the user answers before training. The backend can call
    this with a single day per user and the user's full history.
    """
    validate_columns(days, ["usuario_id", "fecha"], context="días")
    validate_columns(
        sessions,
        ["id", "usuario_id", "fecha", "sueno", "energia", "actividad_extra"],
        context="sesion",
    )
    validate_columns(
        series, ["sesion_id", "ejercicio_id", "tipo", "rpe"], context="serie"
    )
    validate_columns(exercises, ["id", "factor_fatiga"], context="ejercicio")
    validate_columns(
        exercise_muscles,
        ["ejercicio_id", "musculo_id", "factor"],
        context="ejercicio_musculo",
    )
    wanted = days[["usuario_id", "fecha"]].copy()
    wanted["fecha"] = pd.to_datetime(wanted["fecha"]).astype("datetime64[ns]")
    if wanted.empty:
        return wanted.assign(**{column: np.nan for column in HISTORY_FEATURE_COLUMNS})

    users = set(wanted["usuario_id"])
    session_days = sessions.loc[
        sessions["usuario_id"].isin(users),
        ["id", "usuario_id", "fecha", "sueno", "energia", "actividad_extra"],
    ].copy()
    session_days["fecha"] = pd.to_datetime(session_days["fecha"]).astype(
        "datetime64[ns]"
    )

    # 1. Daily grid per user, from the first known day to the last requested day.
    first = (
        pd.concat([wanted, session_days[["usuario_id", "fecha"]]])
        .groupby("usuario_id")["fecha"]
        .min()
    )
    last = wanted.groupby("usuario_id")["fecha"].max()
    first = first.reindex(last.index)
    lengths = ((last - first).dt.days + 1).to_numpy()
    grid = pd.DataFrame(
        {
            "usuario_id": np.repeat(last.index.to_numpy(), lengths),
            "fecha": np.repeat(first.to_numpy(), lengths)
            + pd.to_timedelta(
                np.concatenate([np.arange(n) for n in lengths]), unit="D"
            ),
        }
    )

    # 2. Daily loads: systemic (per series) and local (per muscle).
    effective = series.loc[
        series["tipo"].isin(TIPOS_EFECTIVA)
        & series["sesion_id"].isin(session_days["id"]),
        ["sesion_id", "ejercicio_id", "rpe"],
    ].merge(
        session_days[["id", "usuario_id", "fecha"]].rename(columns={"id": "sesion_id"}),
        on="sesion_id",
    )
    rpe = _as_float(effective["rpe"])
    effective["esfuerzo"] = (0.4 + 0.6 * ((rpe - 5.0) / 5.0).clip(0.0, 1.0)).fillna(
        DEFAULT_EFFORT
    )
    effective = effective.merge(
        exercises[["id", "factor_fatiga"]].rename(columns={"id": "ejercicio_id"}),
        on="ejercicio_id",
        how="left",
    )
    effective["carga_sistemica"] = effective["esfuerzo"] * effective[
        "factor_fatiga"
    ].astype("float64").fillna(0.0)
    systemic = effective.groupby(["usuario_id", "fecha"])["carga_sistemica"].sum()

    per_muscle = effective[["usuario_id", "fecha", "ejercicio_id", "esfuerzo"]].merge(
        exercise_muscles[["ejercicio_id", "musculo_id", "factor"]], on="ejercicio_id"
    )
    per_muscle["carga"] = (
        per_muscle["esfuerzo"]
        * per_muscle["factor"].astype("float64")
        * LOCAL_LOAD_PER_SERIES
    )
    local = per_muscle.pivot_table(
        index=["usuario_id", "fecha"],
        columns="musculo_id",
        values="carga",
        aggfunc="sum",
        fill_value=0.0,
    )

    # 3. Other sport, declared at the next session: assume it was the day before.
    extra = _as_float(session_days["actividad_extra"])
    sport = (
        session_days.assign(
            fecha=session_days["fecha"] - pd.Timedelta(days=1),
            carga=extra.map(SPORT_LOAD).astype("float64"),
        )
        .dropna(subset=["carga"])
        .groupby(["usuario_id", "fecha"])["carga"]
        .sum()
    )

    keys = pd.MultiIndex.from_frame(grid)
    user_index = grid["usuario_id"].to_numpy()
    grid["fatiga_series_ewm"] = _decayed_before(
        systemic.reindex(keys, fill_value=0.0).to_numpy()[:, None],
        user_index,
        SYSTEMIC_TAU_DAYS,
    )[:, 0]
    if local.empty:
        grid["fatiga_muscular_max_ewm"] = 0.0
    else:
        grid["fatiga_muscular_max_ewm"] = _decayed_before(
            local.reindex(keys, fill_value=0.0).to_numpy(), user_index, LOCAL_TAU_DAYS
        ).max(axis=1)
    grid["deporte_ewm"] = _decayed_before(
        sport.reindex(keys, fill_value=0.0).to_numpy()[:, None],
        user_index,
        SYSTEMIC_TAU_DAYS,
    )[:, 0]
    accumulated = grid["fatiga_series_ewm"] + grid["deporte_ewm"]
    grid["fatiga_estimada"] = 100.0 * accumulated / (accumulated + FATIGUE_HALF_LOAD)

    # 4. Questionnaire habits from earlier days only (running means).
    answers = pd.DataFrame(
        {
            "usuario_id": session_days["usuario_id"],
            "fecha": session_days["fecha"],
            "sueno": _as_float(session_days["sueno"]),
            "energia": _as_float(session_days["energia"]),
            "deporte": (extra > 0).astype("float64").where(extra.notna()),
        }
    )
    daily = answers.groupby(["usuario_id", "fecha"]).agg(["sum", "count"])
    daily = daily.reindex(keys, fill_value=0.0)
    before = daily.groupby(level="usuario_id").cumsum() - daily
    for source, column in (
        ("sueno", "sueno_medio_previo"),
        ("energia", "energia_media_previa"),
        ("deporte", "tasa_deporte_previa"),
    ):
        counts = before[(source, "count")].to_numpy(dtype="float64")
        sums = before[(source, "sum")].to_numpy(dtype="float64")
        with np.errstate(invalid="ignore", divide="ignore"):
            grid[column] = np.where(counts > 0, sums / counts, np.nan)

    return wanted.merge(grid, on=["usuario_id", "fecha"], how="left")


# ---------------------------------------------------------------------------
# Input loading and model-matrix helpers
# ---------------------------------------------------------------------------


def load_dataset(
    data_dir: str | Path, user_ids: Collection[int] | None = None
) -> pd.DataFrame:
    """Load source Parquet tables and build the load-change training dataset."""
    # Load only the tables needed to construct the load-change dataset.
    tables = _read_tables(data_dir, LOAD_TABLES)
    if user_ids is not None:
        # Apply one user sample consistently; catalog and program tables have no user key.
        selected = set(user_ids)
        for name in LOAD_TABLES:
            if "usuario_id" in tables[name].columns:
                tables[name] = tables[name][tables[name]["usuario_id"].isin(selected)]
        tables["usuario"] = tables["usuario"][tables["usuario"]["id"].isin(selected)]
    return build_load_features(
        tables["etiquetas_carga"],
        tables["rendimiento_ejercicio"],
        tables["sesion"],
        tables["estado_diario"],
        tables["usuario"],
        tables["ejercicio"],
        tables["programa_ejercicio"],
    )


def day_dataset(
    data_dir: str | Path, user_ids: Collection[int] | None = None
) -> pd.DataFrame:
    """Load source Parquet tables and build the status/fatigue training dataset."""
    # Load and optionally filter the tables needed for daily status and fatigue.
    tables = _read_tables(data_dir, DAY_TABLES)
    if user_ids is not None:
        selected = set(user_ids)
        for name in DAY_TABLES:
            if "usuario_id" in tables[name].columns:
                tables[name] = tables[name][tables[name]["usuario_id"].isin(selected)]
        tables["usuario"] = tables["usuario"][tables["usuario"]["id"].isin(selected)]
    return build_day_features(
        tables["etiquetas_dia"],
        tables["estado_diario"],
        tables["sesion"],
        tables["usuario"],
        tables["serie"],
        tables["ejercicio"],
        tables["ejercicio_musculo"],
    )


def prepare_features(dataset: pd.DataFrame, columns: Collection[str]) -> pd.DataFrame:
    """Convert model inputs to numeric or categorical dtypes for scikit-learn."""
    # Select the caller's approved predictors, excluding identifiers and labels.
    features = dataset[list(columns)].copy()
    for column in features.columns:
        # Preserve categories for tree models; convert numeric and boolean inputs uniformly.
        if pd.api.types.is_bool_dtype(
            features[column]
        ) or pd.api.types.is_numeric_dtype(features[column]):
            features[column] = features[column].astype("float64")
        else:
            features[column] = features[column].astype("category")
    return features


def day_feature_columns(dataset: pd.DataFrame) -> list[str]:
    """Return status/fatigue inputs: base, per-muscle volumes and fatigue history."""
    # Append the generated per-muscle workload columns without hard-coding the catalog.
    muscle_volumes = sorted(
        column for column in dataset.columns if column.startswith("vol_")
    )
    return [*DAY_BASE_FEATURE_COLUMNS, *muscle_volumes, *HISTORY_FEATURE_COLUMNS]


# ---------------------------------------------------------------------------
# Command-line entry point
# ---------------------------------------------------------------------------


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build TrAIn model features from generated Parquet data."
    )
    # Accept input/output paths and reproducible user-level sampling for development runs.
    parser.add_argument("--datos", type=Path, default=Path("train_datos") / "datos")
    parser.add_argument(
        "--salida", type=Path, default=Path("ml") / "artifacts" / "features"
    )
    parser.add_argument("--max-usuarios", type=int, default=None)
    parser.add_argument("--semilla", type=int, default=0)
    args = parser.parse_args()

    user_ids = None
    if args.max_usuarios is not None:
        # Sample whole users so downstream evaluation can keep users disjoint across splits.
        users = leer(args.datos, "usuario")["id"]
        user_ids = users.sample(
            min(len(users), args.max_usuarios), random_state=args.semilla
        ).tolist()

    # Build the two datasets, then persist them as Parquet for the training/evaluation stages.
    load = load_dataset(args.datos, user_ids)
    day = day_dataset(args.datos, user_ids)
    args.salida.mkdir(parents=True, exist_ok=True)
    load.to_parquet(args.salida / "load_features.parquet", index=False)
    day.to_parquet(args.salida / "day_features.parquet", index=False)
    print(f"Cargas: {len(load):,} filas; usuarios: {load['usuario_id'].nunique():,}")
    print(
        f"Estado/fatiga: {len(day):,} filas; usuarios: {day['usuario_id'].nunique():,}"
    )
    print(f"Características guardadas en {args.salida}")


if __name__ == "__main__":
    main()
