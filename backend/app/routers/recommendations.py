"""``GET /users/{id}/recommendations`` (T14): the AI engine on the user's data.

Status of the day, fatigue and a load per exercise of the routine day, with a short
explanation. The result is saved in ``recomendacion`` (one row of ``estado``, one of
``fatiga`` and one of ``carga`` per exercise with a suggestion); asking again for the
same day recomputes it and overwrites those rows.
"""

from __future__ import annotations

import datetime as dt
from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError

from app import repo
from app import schemas as s
from app.db import fetch_all, get_conn
from app.ml import explain, predictor

router = APIRouter(tags=["recommendations"])
Conn = Annotated[psycopg.Connection, Depends(get_conn)]
RESPONSES = {
    404: {"model": s.ErrorResponse, "description": "Not found"},
    503: {"model": s.ErrorResponse, "description": "AI engine not available"},
}
NOT_LOADED = (
    "Los modelos del Motor de IA no están cargados: entrénalos con `python -m ml.train` "
    "(se guardan en ml/artifacts/) y reinicia el backend."
)


def get_engine(request: Request) -> predictor.Engine:
    engine = getattr(request.app.state, "engine", None)
    if engine is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, NOT_LOADED)
    return engine


@router.get("/users/{user_id}/recommendations", response_model=s.Recommendation, responses=RESPONSES)
def get_recommendations(
    user_id: int,
    conn: Conn,
    request: Request,
    date: Annotated[dt.date | None, Query(description="Default: today")] = None,
    program_day: Annotated[int | None, Query(ge=1, le=7, description="Default: program next_day")] = None,
    sleep: Annotated[int | None, Query(ge=1, le=3)] = None,
    body: Annotated[int | None, Query(ge=1, le=3)] = None,
    energy: Annotated[int | None, Query(ge=1, le=3)] = None,
    extra_activity: Annotated[int | None, Query(ge=0, le=2)] = None,
    pain: Annotated[bool | None, Query()] = None,
    pain_zone_id: Annotated[int | None, Query(ge=1)] = None,
) -> s.Recommendation:
    program = repo.get_program(conn, user_id)  # 404 for an unknown user or no program
    engine = get_engine(request)
    date = date or dt.date.today()
    day_number = program_day or program.next_day
    day = next((d for d in program.days if d.day == day_number), None)
    if day is None:
        raise repo.not_found(f"El programa {program.id} no tiene día {day_number}")
    try:  # same rules as the questionnaire of POST /sessions (pain_zone_id needs pain=true)
        s.Questionnaire(
            sleep=sleep, body=body, energy=energy, extra_activity=extra_activity, pain=pain,
            pain_zone_id=pain_zone_id,
        )  # fmt: skip
    except ValidationError as exc:
        raise RequestValidationError(exc.errors(include_url=False, include_context=False)) from exc
    if pain_zone_id is not None:
        if conn.execute("SELECT 1 FROM grupo_muscular WHERE id = %s", (pain_zone_id,)).fetchone() is None:
            raise repo.not_found(f"Grupo muscular {pain_zone_id} no encontrado")

    answers = {"sleep": sleep, "body": body, "energy": energy, "extra_activity": extra_activity, "pain": pain}
    result = build_recommendation(conn, engine, program, date, day, answers)
    _save(conn, result)
    return result


def build_recommendation(
    conn: psycopg.Connection,
    engine: predictor.Engine,
    program: s.Program,
    date: dt.date,
    day: s.ProgramDay,
    answers: dict[str, int | bool | None],
) -> s.Recommendation:
    """The recommendation of ``day`` on ``date``, without saving it (the agent's
    ``get_recommendation`` tool uses it too). ``answers``: the questionnaire
    (``sleep``, ``body``, ``energy``, ``extra_activity``, ``pain``; ``None`` if not answered)."""
    user_id = program.user_id
    day_number = day.day
    sleep, body, energy = answers.get("sleep"), answers.get("body"), answers.get("energy")
    extra_activity, pain = answers.get("extra_activity"), answers.get("pain")
    answers = {"sleep": sleep, "body": body, "energy": energy, "extra_activity": extra_activity, "pain": pain}
    questionnaire_used = any(v is not None for v in answers.values())
    data = predictor.read_user_data(
        conn,
        user_id,
        date,
        program.id,
        day_number,
        {predictor.QUESTIONNAIRE_FIELDS[k]: (None if v is None else float(v)) for k, v in answers.items()},
    )
    prediction, day_row = predictor.predict_status(engine, data)
    planned = _planned(conn, [x.exercise_id for x in day.exercises])
    loads = predictor.predict_loads(engine, data, [planned[x.exercise_id] for x in day.exercises])

    items = [
        s.LoadRecommendation(
            exercise_id=x.exercise_id,
            exercise_name=x.exercise_name,
            load_type=x.load_type,
            target_sets=x.target_sets,
            target_reps=x.target_reps,
            target_rpe=x.target_rpe,
            last_date=loads[x.exercise_id].last_date,
            last_load_kg=loads[x.exercise_id].last_load_kg,
            change_kg=loads[x.exercise_id].change_kg,
            suggested_load_kg=loads[x.exercise_id].suggested_load_kg,
            capped=loads[x.exercise_id].capped,
        )
        for x in day.exercises
    ]
    fatigue = round(prediction.fatigue, 1)
    probabilities = {
        k: round(prediction.probabilities.get(k, 0.0), 3) for k in ("entrenar", "suave", "descansar")
    }
    context = explain.Context(
        status=prediction.status,
        fatigue=fatigue,
        sleep=sleep,
        body=body,
        energy=energy,
        extra_activity=extra_activity,
        pain=pain,
        consecutive_sessions=predictor.as_float(day_row.get("sesiones_consecutivas")),
        loads_up=sum(1 for x in items if x.change_kg is not None and x.change_kg > 0),
        loads_same=sum(1 for x in items if x.change_kg is not None and x.change_kg == 0),
        loads_down=sum(1 for x in items if x.change_kg is not None and x.change_kg < 0),
        loads_capped=sum(1 for x in items if x.capped),
        loads_without_history=sum(
            1
            for x in day.exercises
            if planned[x.exercise_id].modeled and loads[x.exercise_id].last_date is None
        ),
    )
    return s.Recommendation(
        user_id=user_id,
        date=date,
        program_day=day_number,
        status=prediction.status,
        status_probabilities=s.StatusProbabilities(**probabilities),
        fatigue=fatigue,
        loads=items,
        explanation=explain.explain(context, questionnaire_used),
        questionnaire_used=questionnaire_used,
        model_version=engine.version,
        generated_at=dt.datetime.now(dt.UTC).replace(microsecond=0),
    )


def _planned(conn: psycopg.Connection, exercise_ids: list[int]) -> dict[int, predictor.PlannedExercise]:
    rows = fetch_all(
        conn,
        """
        SELECT e.id, e.tipo_carga, e.en_modelo_carga, e.incremento_kg::float8 AS incremento_kg,
               g.nombre AS grupo, p.nombre AS patron
        FROM ejercicio e
        JOIN grupo_muscular g ON g.id = e.grupo_id
        JOIN patron_movimiento p ON p.id = e.patron_id
        WHERE e.id = ANY(%s)
        """,
        (exercise_ids,),
    )
    return {
        r["id"]: predictor.PlannedExercise(
            exercise_id=r["id"],
            load_type=r["tipo_carga"],
            in_load_model=r["en_modelo_carga"],
            increment_kg=r["incremento_kg"],
            lower_body=repo.is_lower_body(r["grupo"], r["patron"]),
        )
        for r in rows
    }


def _save(conn: psycopg.Connection, r: s.Recommendation) -> None:
    """Overwrite the day's rows of ``recomendacion``."""
    conn.execute("DELETE FROM recomendacion WHERE usuario_id = %s AND fecha = %s", (r.user_id, r.date))
    rows = [
        (r.user_id, r.date, "estado", None, None, r.status, r.model_version, r.generated_at),
        (r.user_id, r.date, "fatiga", None, r.fatigue, None, r.model_version, r.generated_at),
    ]
    rows += [
        (
            r.user_id,
            r.date,
            "carga",
            x.exercise_id,
            x.suggested_load_kg,
            None,
            r.model_version,
            r.generated_at,
        )
        for x in r.loads
        if x.suggested_load_kg is not None
    ]
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO recomendacion (usuario_id, fecha, tipo, ejercicio_id, valor_num, clase, "
            "modelo_version, generado_en) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            rows,
        )
