"""Feature engineering for the TrAIn training datasets.

The input tables are the Parquet files produced by ``train_datos/generar.py``.
Labels stay in the returned datasets, while feature matrices are selected
explicitly so identifiers and targets cannot accidentally enter a model.
"""

from __future__ import annotations

import argparse
from collections.abc import Collection
from pathlib import Path

import pandas as pd

from train_datos.simulador.formulas import pct_1rm
from train_datos.simulador.salida import leer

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
DAY_TABLES = ("etiquetas_dia", "estado_diario", "sesion", "usuario")
QUESTIONNAIRE_COLUMNS = ["sueno", "cuerpo", "energia", "actividad_extra", "dolor"]

# Supervised targets stored in the corresponding label tables.
LOAD_TARGET = "cambio_kg"
DAY_TARGET = "clase_estado"
FATIGUE_TARGET = "fatiga"


# ---------------------------------------------------------------------------
# Dataset construction
# ---------------------------------------------------------------------------


def _read_tables(
    data_dir: str | Path, names: Collection[str]
) -> dict[str, pd.DataFrame]:
    base = Path(data_dir)
    return {name: leer(base, name) for name in names}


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
    return dataset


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
    """Return status/fatigue inputs, including the derived per-muscle volumes."""
    # Append the generated per-muscle workload columns without hard-coding the catalog.
    muscle_volumes = sorted(
        column for column in dataset.columns if column.startswith("vol_")
    )
    return [*DAY_BASE_FEATURE_COLUMNS, *muscle_volumes]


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
