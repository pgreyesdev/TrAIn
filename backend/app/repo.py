"""Queries that turn PostgreSQL rows (Spanish column names) into API models (T03 contract).

The mapping of names is the one in ``docs/api.md`` §3.8.
"""

from __future__ import annotations

import datetime as dt
import random

import psycopg
from fastapi import HTTPException, status

from app import schemas as s
from app.db import fetch_all, fetch_one
from app.i18n import muscle_group_en
from train_datos.simulador import catalogo, programas


def not_found(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, detail)


# ---------------------------------------------------------------------------
# Catalog (layer 1)
# ---------------------------------------------------------------------------


def list_muscle_groups(conn: psycopg.Connection) -> list[s.MuscleGroup]:
    rows = fetch_all(conn, "SELECT id, nombre FROM grupo_muscular ORDER BY id")
    return [s.MuscleGroup(id=r["id"], name=muscle_group_en(r["nombre"])) for r in rows]


def is_lower_body(group: str, pattern: str) -> bool:
    """Same rule as ``catalogo.cargar`` (``Ejercicio.inferior``), which ``tope_seguridad`` uses."""
    return group in catalogo.GRUPOS_TREN_INFERIOR or pattern == "gemelo"


def list_exercises(conn: psycopg.Connection) -> list[s.Exercise]:
    rows = fetch_all(
        conn,
        """
        SELECT e.id, e.nombre_es, e.nombre_en, e.grupo_id, g.nombre AS grupo, p.nombre AS patron,
               e.mecanica, e.equipamiento, e.tipo_carga, e.lateralidad,
               e.incremento_kg::float8 AS incremento_kg, e.reps_min, e.reps_max, e.en_modelo_carga
        FROM ejercicio e
        JOIN grupo_muscular g ON g.id = e.grupo_id
        JOIN patron_movimiento p ON p.id = e.patron_id
        ORDER BY e.id
        """,
    )
    return [
        s.Exercise(
            id=r["id"],
            name=r["nombre_es"],
            name_en=r["nombre_en"],
            muscle_group=s.MuscleGroup(id=r["grupo_id"], name=muscle_group_en(r["grupo"])),
            pattern=r["patron"],
            mechanics=r["mecanica"],
            equipment=r["equipamiento"],
            load_type=r["tipo_carga"],
            laterality=r["lateralidad"],
            increment_kg=r["incremento_kg"],
            reps_min=r["reps_min"],
            reps_max=r["reps_max"],
            lower_body=is_lower_body(r["grupo"], r["patron"]),
            in_load_model=r["en_modelo_carga"],
        )
        for r in rows
    ]


# ---------------------------------------------------------------------------
# Users (layer 2)
# ---------------------------------------------------------------------------

_USER_SQL = """
    SELECT u.id, u.sexo, u.fecha_nacimiento, u.altura_cm, u.nivel, u.objetivo, u.dias_semana,
           u.fecha_alta, u.es_sintetico,
           (SELECT m.peso_kg FROM medida_corporal m WHERE m.usuario_id = u.id
            ORDER BY m.fecha DESC, m.id DESC LIMIT 1) AS peso_kg
    FROM usuario u WHERE u.id = %(uid)s
"""


def get_user(conn: psycopg.Connection, user_id: int) -> s.User:
    r = fetch_one(conn, _USER_SQL, {"uid": user_id})
    if r is None:
        raise not_found(f"User {user_id} not found")
    return s.User(
        id=r["id"],
        sex=r["sexo"],
        birth_date=r["fecha_nacimiento"],
        height_cm=r["altura_cm"],
        weight_kg=r["peso_kg"],
        level=r["nivel"],
        goal=r["objetivo"],
        days_per_week=r["dias_semana"],
        signup_date=r["fecha_alta"],
        synthetic=r["es_sintetico"],
    )


def list_users(conn: psycopg.Connection, limit: int = 200, offset: int = 0) -> list[s.UserSummary]:
    rows = fetch_all(
        conn,
        """
        SELECT u.id, u.nivel, u.objetivo, u.dias_semana, u.fecha_alta, u.es_sintetico,
               count(se.id) AS sesiones, max(se.fecha) AS ultima
        FROM usuario u LEFT JOIN sesion se ON se.usuario_id = u.id
        GROUP BY u.id ORDER BY u.id LIMIT %(limit)s OFFSET %(offset)s
        """,
        {"limit": limit, "offset": offset},
    )
    return [
        s.UserSummary(
            id=r["id"],
            level=r["nivel"],
            goal=r["objetivo"],
            days_per_week=r["dias_semana"],
            signup_date=r["fecha_alta"],
            synthetic=r["es_sintetico"],
            session_count=r["sesiones"],
            last_session_date=r["ultima"],
        )
        for r in rows
    ]


def require_user(conn: psycopg.Connection, user_id: int) -> None:
    if fetch_one(conn, "SELECT 1 FROM usuario WHERE id = %(uid)s", {"uid": user_id}) is None:
        raise not_found(f"User {user_id} not found")


def can_do(level: str):
    """Exercises a new user can be given. Without strength data, weighted pull-ups
    (``corporal_lastre``) are left out for beginners; the simulator uses the e1RM."""

    def check(exercise: catalogo.Ejercicio) -> bool:
        return not (exercise.tipo_carga == "corporal_lastre" and level == "principiante")

    return check


def create_user(conn: psycopg.Connection, data: s.UserCreate, today: dt.date | None = None) -> s.User:
    """User, first body measurement and an active program built with ``programas.construir``."""
    today = today or dt.date.today()
    user_id = fetch_one(
        conn,
        """
        INSERT INTO usuario (sexo, fecha_nacimiento, altura_cm, nivel, objetivo, dias_semana,
                             fecha_alta, es_sintetico)
        VALUES (%(sex)s, %(birth)s, %(height)s, %(level)s, %(goal)s, %(days)s, %(today)s, FALSE)
        RETURNING id
        """,
        {
            "sex": data.sex,
            "birth": data.birth_date,
            "height": data.height_cm,
            "level": data.level,
            "goal": data.goal,
            "days": data.days_per_week,
            "today": today,
        },
    )["id"]
    conn.execute(
        "INSERT INTO medida_corporal (usuario_id, fecha, peso_kg) VALUES (%s, %s, %s)",
        (user_id, today, data.weight_kg),
    )
    create_program(conn, user_id, data.days_per_week, data.goal, data.level, today, data.split)
    return get_user(conn, user_id)


def create_program(
    conn: psycopg.Connection,
    user_id: int,
    days_per_week: int,
    goal: str,
    level: str,
    start: dt.date,
    split: str | None = None,
    version: int = 1,
) -> int:
    """Builds a routine with ``programas.construir`` and makes it the active program.

    Seeded with the user id (and the version after the first one): the same user always
    gets the same first routine, and asking for a new one gives other exercises."""
    seed = f"programa-{user_id}" if version == 1 else f"programa-{user_id}-{version}"
    split, days = programas.construir(
        random.Random(seed), days_per_week, goal, level, catalogo.cargar(), can_do(level), split
    )
    rows = [
        (day, order, exercise.id, sets, reps, rpe)
        for day, prescriptions in enumerate(days, start=1)
        for order, (exercise, sets, reps, rpe) in enumerate(prescriptions, start=1)
    ]
    return _save_program(conn, user_id, split, start, rows)


def _save_program(
    conn: psycopg.Connection,
    user_id: int,
    split: str,
    start: dt.date,
    rows: list[tuple[int, int, int, int, int | None, float | None]],
) -> int:
    """Deactivates the current program (kept as history) and inserts the new one.
    ``rows``: (day, order, exercise_id, sets, reps, rpe)."""
    conn.execute(
        "UPDATE programa SET activo = FALSE, fecha_fin = GREATEST(fecha_inicio, %s::date) "
        "WHERE usuario_id = %s AND activo",
        (start - dt.timedelta(days=1), user_id),
    )
    program_id = fetch_one(
        conn,
        "INSERT INTO programa (usuario_id, tipo_division, fecha_inicio, activo) "
        "VALUES (%s, %s, %s, TRUE) RETURNING id",
        (user_id, split, start),
    )["id"]
    rows = [(program_id, *row) for row in rows]
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO programa_ejercicio (programa_id, dia, orden, ejercicio_id, series_obj, "
            "reps_obj, rpe_obj) VALUES (%s, %s, %s, %s, %s, %s, %s)",
            rows,
        )
    return program_id


def _program_count(conn: psycopg.Connection, user_id: int) -> int:
    return fetch_one(conn, "SELECT count(*) AS n FROM programa WHERE usuario_id = %s", (user_id,))["n"]


def _set_days_per_week(conn: psycopg.Connection, user_id: int, days: int) -> None:
    """``usuario.dias_semana`` follows the active routine (the AI engine uses it)."""
    conn.execute("UPDATE usuario SET dias_semana = %s WHERE id = %s", (days, user_id))


def generate_program(
    conn: psycopg.Connection, user_id: int, data: s.ProgramGenerate, today: dt.date | None = None
) -> s.Program:
    """``POST /users/{id}/program``: a new automatic routine (new version)."""
    user = get_user(conn, user_id)
    create_program(
        conn,
        user_id,
        data.days_per_week,
        user.goal,
        user.level,
        today or dt.date.today(),
        data.split,
        version=_program_count(conn, user_id) + 1,
    )
    _set_days_per_week(conn, user_id, data.days_per_week)
    return get_program(conn, user_id)


def update_program(
    conn: psycopg.Connection, user_id: int, data: s.ProgramUpdate, today: dt.date | None = None
) -> s.Program:
    """``PUT /users/{id}/program``: the routine edited by the user, saved as a new version."""
    current = get_program(conn, user_id)  # 404 for an unknown user or no program
    ids = sorted({x.exercise_id for d in data.days for x in d.exercises})
    found = {
        r["id"]: r["tipo_carga"]
        for r in fetch_all(conn, "SELECT id, tipo_carga FROM ejercicio WHERE id = ANY(%s)", (ids,))
    }
    missing = [i for i in ids if i not in found]
    if missing:
        raise not_found(f"Exercise {missing[0]} not found")
    split = data.split or (current.split if len(data.days) == len(current.days) else s.Split.other.value)
    rows = [
        (day, order, x.exercise_id, x.target_sets, x.target_reps, x.target_rpe)
        for day, d in enumerate(data.days, start=1)
        for order, x in enumerate(d.exercises, start=1)
    ]
    _save_program(conn, user_id, split, today or dt.date.today(), rows)
    _set_days_per_week(conn, user_id, len(data.days))
    return get_program(conn, user_id)


# ---------------------------------------------------------------------------
# Program (layer 2)
# ---------------------------------------------------------------------------


def get_program(conn: psycopg.Connection, user_id: int) -> s.Program:
    require_user(conn, user_id)
    program = fetch_one(
        conn,
        "SELECT id, tipo_division, fecha_inicio FROM programa WHERE usuario_id = %(uid)s AND activo "
        "ORDER BY fecha_inicio DESC, id DESC LIMIT 1",
        {"uid": user_id},
    )
    if program is None:
        raise not_found(f"User {user_id} has no active program")
    rows = fetch_all(
        conn,
        """
        SELECT pe.dia, pe.orden, pe.ejercicio_id, e.nombre_en, e.tipo_carga, pe.series_obj,
               pe.reps_obj, pe.rpe_obj::float8 AS rpe_obj
        FROM programa_ejercicio pe JOIN ejercicio e ON e.id = pe.ejercicio_id
        WHERE pe.programa_id = %(pid)s ORDER BY pe.dia, pe.orden
        """,
        {"pid": program["id"]},
    )
    days: dict[int, list[s.ProgramExercise]] = {}
    for r in rows:
        days.setdefault(r["dia"], []).append(
            s.ProgramExercise(
                order=r["orden"],
                exercise_id=r["ejercicio_id"],
                exercise_name=r["nombre_en"],
                load_type=r["tipo_carga"],
                target_sets=r["series_obj"],
                target_reps=r["reps_obj"],
                target_rpe=r["rpe_obj"],
            )
        )
    return s.Program(
        id=program["id"],
        user_id=user_id,
        split=program["tipo_division"],
        start_date=program["fecha_inicio"],
        days=[s.ProgramDay(day=d, exercises=x) for d, x in sorted(days.items())],
        next_day=next_day(conn, program["id"], max(days, default=1), user_id),
        version=fetch_one(
            conn,
            "SELECT count(*) AS n FROM programa WHERE usuario_id = %s AND id <= %s",
            (user_id, program["id"]),
        )["n"],
    )


def next_day(conn: psycopg.Connection, program_id: int, n_days: int, user_id: int | None = None) -> int:
    """The day after the last session's routine day (of this program), cyclic; 1 if none.

    A new version of the routine (T26) has no sessions yet: it continues from the user's
    last session of an earlier program when that day still exists, so editing the routine
    in the middle of the week does not send the user back to day 1."""
    last = fetch_one(
        conn,
        "SELECT dia_programa FROM sesion WHERE programa_id = %(pid)s AND dia_programa IS NOT NULL "
        "ORDER BY fecha DESC, id DESC LIMIT 1",
        {"pid": program_id},
    )
    if last is None and user_id is not None:
        last = fetch_one(
            conn,
            "SELECT dia_programa FROM sesion WHERE usuario_id = %(uid)s AND programa_id <> %(pid)s "
            "AND dia_programa IS NOT NULL ORDER BY fecha DESC, id DESC LIMIT 1",
            {"uid": user_id, "pid": program_id},
        )
        if last is not None and last["dia_programa"] > n_days:
            last = None
    if last is None:
        return 1
    return last["dia_programa"] % n_days + 1


# ---------------------------------------------------------------------------
# Sessions and sets (layer 2)
# ---------------------------------------------------------------------------

_SET_COLUMNS = {  # JSON field -> column of `serie`
    "exercise_id": "ejercicio_id",
    "exercise_order": "orden_ejercicio",
    "set_number": "num_serie",
    "type": "tipo",
    "target_reps": "reps_obj",
    "reps": "reps",
    "load_kg": "carga_kg",
    "added_kg": "lastre_kg",
    "assistance_kg": "asistencia_kg",
    "duration_s": "duracion_s",
    "distance_m": "distancia_m",
    "rpe": "rpe",
    "completed": "completada",
}
_QUESTIONNAIRE_COLUMNS = {  # JSON field -> column of `sesion`
    "sleep": "sueno",
    "body": "cuerpo",
    "energy": "energia",
    "extra_activity": "actividad_extra",
    "pain": "dolor",
    "pain_zone_id": "zona_dolor_id",
}


def _check_session(conn: psycopg.Connection, data: s.SessionCreate) -> None:
    require_user(conn, data.user_id)
    exercise_ids = sorted({x.exercise_id for x in data.sets})
    found = {r["id"] for r in fetch_all(conn, "SELECT id FROM ejercicio WHERE id = ANY(%s)", (exercise_ids,))}
    missing = [i for i in exercise_ids if i not in found]
    if missing:
        raise not_found(f"Exercise {missing[0]} not found")
    if data.program_id is not None:
        owner = fetch_one(conn, "SELECT usuario_id FROM programa WHERE id = %s", (data.program_id,))
        if owner is None or owner["usuario_id"] != data.user_id:
            raise not_found(f"Program {data.program_id} not found for user {data.user_id}")
    zone = data.questionnaire.pain_zone_id if data.questionnaire else None
    if zone is not None and fetch_one(conn, "SELECT 1 FROM grupo_muscular WHERE id = %s", (zone,)) is None:
        raise not_found(f"Muscle group {zone} not found")
    duplicate = fetch_one(
        conn,
        """
        SELECT id FROM sesion
        WHERE usuario_id = %(uid)s AND fecha = %(date)s
          AND dia_programa IS NOT DISTINCT FROM %(day)s AND hora_inicio IS NOT DISTINCT FROM %(time)s
        LIMIT 1
        """,
        {"uid": data.user_id, "date": data.date, "day": data.program_day, "time": data.start_time},
    )
    if duplicate is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"There is already a session ({duplicate['id']}) of that routine day at that date and time",
        )


def insert_session(conn: psycopg.Connection, data: s.SessionCreate) -> int:
    """Saves the session with its questionnaire and sets. Returns the new session id."""
    _check_session(conn, data)
    q = (data.questionnaire or s.Questionnaire()).model_dump()
    session_id = fetch_one(
        conn,
        f"""
        INSERT INTO sesion (usuario_id, programa_id, dia_programa, fecha, hora_inicio, duracion_min,
                            {", ".join(_QUESTIONNAIRE_COLUMNS.values())}, dureza_sesion, notas)
        VALUES (%(user_id)s, %(program_id)s, %(program_day)s, %(date)s, %(start_time)s,
                %(duration_min)s, {", ".join(f"%({k})s" for k in _QUESTIONNAIRE_COLUMNS)},
                %(session_hardness)s, %(notes)s)
        RETURNING id
        """,
        data.model_dump(exclude={"sets", "questionnaire"}) | q,
    )["id"]
    rows = [(session_id, *(x.model_dump()[k] for k in _SET_COLUMNS)) for x in data.sets]
    with conn.cursor() as cur:
        cur.executemany(
            f"INSERT INTO serie (sesion_id, {', '.join(_SET_COLUMNS.values())}) "
            f"VALUES ({', '.join(['%s'] * (len(_SET_COLUMNS) + 1))})",
            rows,
        )
    return session_id


def delete_session(conn: psycopg.Connection, user_id: int, session_id: int) -> None:
    """Deletes one session of the user; `serie` and `rendimiento_ejercicio` cascade."""
    require_user(conn, user_id)
    deleted = fetch_one(
        conn,
        "DELETE FROM sesion WHERE id = %(sid)s AND usuario_id = %(uid)s RETURNING id",
        {"sid": session_id, "uid": user_id},
    )
    if deleted is None:
        raise not_found(f"Session {session_id} not found for user {user_id}")


def list_sessions(
    conn: psycopg.Connection,
    user_id: int,
    date_from: dt.date | None = None,
    date_to: dt.date | None = None,
    limit: int = 20,
    session_ids: list[int] | None = None,
) -> list[s.Session]:
    """Sessions with their sets, most recent first."""
    sessions = fetch_all(
        conn,
        f"""
        SELECT id, usuario_id, programa_id, dia_programa, fecha, hora_inicio, duracion_min,
               {", ".join(_QUESTIONNAIRE_COLUMNS.values())}, dureza_sesion, notas
        FROM sesion
        WHERE usuario_id = %(uid)s
          AND (%(from)s::date IS NULL OR fecha >= %(from)s)
          AND (%(to)s::date IS NULL OR fecha <= %(to)s)
          AND (%(ids)s::bigint[] IS NULL OR id = ANY(%(ids)s))
        ORDER BY fecha DESC, hora_inicio DESC NULLS LAST, id DESC
        LIMIT %(limit)s
        """,
        {"uid": user_id, "from": date_from, "to": date_to, "ids": session_ids, "limit": limit},
    )
    if not sessions:
        return []
    sets_by_session: dict[int, list[s.SetOut]] = {}
    for r in fetch_all(
        conn,
        f"""
        SELECT id, sesion_id, {", ".join(c for c in _SET_COLUMNS.values() if c != "rpe")},
               rpe::float8 AS rpe
        FROM serie WHERE sesion_id = ANY(%s) ORDER BY sesion_id, orden_ejercicio, num_serie
        """,
        ([x["id"] for x in sessions],),
    ):
        sets_by_session.setdefault(r["sesion_id"], []).append(
            s.SetOut(id=r["id"], **{k: r[c] for k, c in _SET_COLUMNS.items()})
        )
    return [_session(r, sets_by_session.get(r["id"], [])) for r in sessions]


def _session(r: dict, sets: list[s.SetOut]) -> s.Session:
    answers = {k: r[c] for k, c in _QUESTIONNAIRE_COLUMNS.items()}
    return s.Session(
        id=r["id"],
        user_id=r["usuario_id"],
        program_id=r["programa_id"],
        program_day=r["dia_programa"],
        date=r["fecha"],
        start_time=r["hora_inicio"],
        duration_min=r["duracion_min"],
        questionnaire=s.Questionnaire(**answers) if any(v is not None for v in answers.values()) else None,
        session_hardness=r["dureza_sesion"],
        notes=r["notas"],
        sets=sets,
    )


# ---------------------------------------------------------------------------
# Progress (layer 3)
# ---------------------------------------------------------------------------


def get_progress(
    conn: psycopg.Connection,
    user_id: int,
    exercise_id: int,
    date_from: dt.date | None = None,
    date_to: dt.date | None = None,
) -> s.Progress:
    require_user(conn, user_id)
    exercise = fetch_one(conn, "SELECT id, nombre_en FROM ejercicio WHERE id = %s", (exercise_id,))
    if exercise is None:
        raise not_found(f"Exercise {exercise_id} not found")
    rows = fetch_all(
        conn,
        """
        SELECT fecha, sesion_id, e1rm, carga_efectiva_top, reps_top, rpe_top, volumen_kg,
               series_efectivas
        FROM rendimiento_ejercicio
        WHERE usuario_id = %(uid)s AND ejercicio_id = %(eid)s
          AND (%(from)s::date IS NULL OR fecha >= %(from)s)
          AND (%(to)s::date IS NULL OR fecha <= %(to)s)
        ORDER BY fecha, sesion_id
        """,
        {"uid": user_id, "eid": exercise_id, "from": date_from, "to": date_to},
    )
    return s.Progress(
        user_id=user_id,
        exercise_id=exercise["id"],
        exercise_name=exercise["nombre_en"],
        points=[
            s.ProgressPoint(
                date=r["fecha"],
                session_id=r["sesion_id"],
                e1rm=_round(r["e1rm"]),
                top_load_kg=_round(r["carga_efectiva_top"]),
                top_reps=r["reps_top"],
                top_rpe=_round(r["rpe_top"]),
                volume_kg=_round(r["volumen_kg"]),
                working_sets=r["series_efectivas"],
            )
            for r in rows
        ],
    )


def _round(value: float | None, digits: int = 2) -> float | None:
    """REAL columns come back as float32 noise (104.00000762...)."""
    return None if value is None else round(value, digits)


# ---------------------------------------------------------------------------
# Nutrition (rules module, T22)
# ---------------------------------------------------------------------------


def get_nutrition(conn: psycopg.Connection, user_id: int, today: dt.date | None = None) -> s.Nutrition:
    from app.rules import nutrition

    user = get_user(conn, user_id)
    if user.weight_kg is None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"User {user_id} has no recorded weight")
    minutes = fetch_one(
        conn,
        "SELECT avg(duracion_min)::float8 AS m FROM (SELECT duracion_min FROM sesion "
        "WHERE usuario_id = %(uid)s AND duracion_min IS NOT NULL ORDER BY fecha DESC, id DESC LIMIT 10) x",
        {"uid": user_id},
    )["m"]
    result = nutrition.plan(
        nutrition.NutritionInput(
            weight_kg=user.weight_kg,
            goal=user.goal,
            days_per_week=user.days_per_week,
            sex=user.sex,
            height_cm=user.height_cm,
            birth_date=user.birth_date,
            session_minutes=minutes,
        ),
        today,
    )
    return s.Nutrition(
        user_id=user_id,
        weight_kg=user.weight_kg,
        goal=user.goal,
        water_rest_l=result.water_rest_l,
        water_training_l=result.water_training_l,
        water_pre_workout_ml=list(result.water_pre_workout_ml),
        protein_g=result.protein_g,
        protein_per_meal_g=result.protein_per_meal_g,
        energy_kcal=result.energy_kcal,
        fat_g=result.fat_g,
        carbs_g=result.carbs_g,
        method=result.method,
        notes=result.notes,
        disclaimer=nutrition.DISCLAIMER,
    )
