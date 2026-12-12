"""Tools of the agent (T20): the user's data, read from PostgreSQL.

- ``get_recommendation``: status of the day, fatigue and suggested loads.
- ``get_history``: recent sessions with their sets and questionnaire.
- ``get_progress``: evolution of one exercise (``rendimiento_ejercicio``).

The user is always the one of the request: the LLM cannot choose another
``user_id``. Results go back to the LLM as JSON with Spanish keys and labels (the
words of the database) and English exercise names; the system prompt tells the LLM
to answer in English. A failing tool returns
``{"error": ...}`` instead of breaking the chat (each call runs in a savepoint, so
a failed query does not abort the request's transaction).
"""

from __future__ import annotations

import datetime as dt
import json
import logging
from collections.abc import Callable
from typing import Any

import psycopg
from fastapi import HTTPException

from app import repo
from app import schemas as s
from app.agent.llm import ToolCall, ToolSpec
from app.agent.rag import normalize, tokenize
from app.db import fetch_all
from app.ml import predictor

log = logging.getLogger(__name__)

MAX_RESULT_CHARS = 8000
HISTORY_DAYS = (14, 1, 90)  # default, min, max
HISTORY_MAX_SESSIONS = 20
PROGRESS_DAYS = (90, 7, 730)
PROGRESS_MAX_POINTS = 12

TOOLS: tuple[ToolSpec, ...] = (
    ToolSpec(
        name="get_recommendation",
        description=(
            "Recomendación de TrAIn para la persona en una fecha (por defecto hoy): estado del día "
            "(entrenar, suave o descansar), fatiga 0-100 y carga sugerida para cada ejercicio del día de "
            "rutina. Si ya la consultó en la pantalla Hoy, devuelve esa (con su cuestionario); si no, la "
            "calcula sin cuestionario."
        ),
        parameters={
            "type": "object",
            "properties": {
                "date": {"type": "string", "description": "Fecha YYYY-MM-DD. Por defecto, hoy."},
            },
            "additionalProperties": False,
        },
    ),
    ToolSpec(
        name="get_history",
        description=(
            "Sesiones recientes de la persona, de la más reciente a la más antigua: fecha, día de rutina, "
            "cuestionario previo, dureza y, por ejercicio, las series (carga x repeticiones @RPE). Sirve "
            "para explicar una recomendación con lo que hizo en sus últimas sesiones."
        ),
        parameters={
            "type": "object",
            "properties": {
                "days": {
                    "type": "integer",
                    "minimum": HISTORY_DAYS[1],
                    "maximum": HISTORY_DAYS[2],
                    "description": f"Días hacia atrás desde hoy. Por defecto {HISTORY_DAYS[0]}.",
                },
                "exercise": {
                    "type": "string",
                    "description": "Nombre de un ejercicio para ver solo sus series (opcional).",
                },
            },
            "additionalProperties": False,
        },
    ),
    ToolSpec(
        name="get_progress",
        description=(
            "Evolución de un ejercicio de la persona: e1RM (1RM estimado), carga top, repeticiones y RPE "
            "por sesión, con el primer y el último valor del periodo y el mejor e1RM."
        ),
        parameters={
            "type": "object",
            "properties": {
                "exercise": {"type": "string", "description": "Nombre del ejercicio, p. ej. 'press banca'."},
                "days": {
                    "type": "integer",
                    "minimum": PROGRESS_DAYS[1],
                    "maximum": PROGRESS_DAYS[2],
                    "description": f"Días hacia atrás desde hoy. Por defecto {PROGRESS_DAYS[0]}.",
                },
            },
            "required": ["exercise"],
            "additionalProperties": False,
        },
    ),
)
TOOL_NAMES = tuple(t.name for t in TOOLS)

SLEEP = {1: "mal", 2: "normal", 3: "bien"}
BODY = {1: "fresco", 2: "algo cargado", 3: "muy cargado"}
ENERGY = {1: "baja", 2: "normal", 3: "alta"}
EXTRA = {0: "no", 1: "suave", 2: "intenso"}
HARDNESS = {1: "fácil", 2: "moderada", 3: "dura", 4: "al límite"}


class ToolError(Exception):
    """A problem the LLM should read (bad arguments, unknown exercise...)."""


class ToolBox:
    """The tools bound to one request: its DB connection, user and AI engine."""

    def __init__(
        self,
        conn: psycopg.Connection,
        user_id: int,
        engine: predictor.Engine | None = None,
        today: dt.date | None = None,
    ) -> None:
        self.conn = conn
        self.user_id = user_id
        self.engine = engine
        self.today = today or dt.date.today()
        self._exercises: list[s.Exercise] | None = None
        self._handlers: dict[str, Callable[..., dict[str, Any]]] = {
            "get_recommendation": self.get_recommendation,
            "get_history": self.get_history,
            "get_progress": self.get_progress,
        }

    def run(self, call: ToolCall) -> str:
        """Run one call and return its result as JSON text (never raises)."""
        handler = self._handlers.get(call.name)
        if handler is None:
            result: dict[str, Any] = {"error": f"Herramienta desconocida: {call.name}"}
        else:
            try:
                with self.conn.transaction():  # savepoint
                    result = handler(**call.arguments)
            except TypeError as exc:
                result = {"error": f"Argumentos no válidos para {call.name}: {exc}"}
            except ToolError as exc:
                result = {"error": str(exc)}
            except HTTPException as exc:
                result = {"error": str(exc.detail)}
            except Exception:  # noqa: BLE001 - the chat must answer anyway
                log.exception("Tool %s failed", call.name)
                result = {"error": "No se han podido leer los datos ahora mismo."}
        text = json.dumps(result, ensure_ascii=False, default=str, separators=(",", ":"))
        if len(text) > MAX_RESULT_CHARS:
            text = text[:MAX_RESULT_CHARS] + "…(recortado)"
        return text

    # ------------------------------------------------------------------
    # get_recommendation
    # ------------------------------------------------------------------

    def get_recommendation(self, date: str | None = None) -> dict[str, Any]:
        day = _parse_date(date) or self.today
        stored = self._stored_recommendation(day)
        if stored is not None:
            return stored
        if self.engine is None:
            return {
                "fecha": day,
                "error": "No hay recomendación guardada para esta fecha y los modelos del Motor de IA "
                "no están cargados.",
            }
        from app.routers.recommendations import build_recommendation  # avoid an import cycle

        program = repo.get_program(self.conn, self.user_id)
        program_day = next(d for d in program.days if d.day == program.next_day)
        r = build_recommendation(self.conn, self.engine, program, day, program_day, {})
        return {
            "fecha": r.date,
            "origen": "calculada ahora sin cuestionario (la persona no ha abierto Hoy en esta fecha)",
            "dia_rutina": r.program_day,
            "estado": r.status,
            "probabilidades": r.status_probabilities.model_dump(),
            "fatiga": r.fatigue,
            "explicacion": r.explanation,
            "cargas": [
                {
                    "ejercicio": x.exercise_name,
                    "series_objetivo": x.target_sets,
                    "reps_objetivo": x.target_reps,
                    "rpe_objetivo": x.target_rpe,
                    "ultima_fecha": x.last_date,
                    "ultima_carga_kg": x.last_load_kg,
                    "cambio_kg": x.change_kg,
                    "carga_sugerida_kg": x.suggested_load_kg,
                    "limitada_por_tope_seguridad": x.capped,
                }
                for x in r.loads
            ],
            "version_modelo": r.model_version,
        }

    def _stored_recommendation(self, day: dt.date) -> dict[str, Any] | None:
        rows = fetch_all(
            self.conn,
            """
            SELECT r.tipo, r.ejercicio_id, r.valor_num::float8 AS valor_num, r.clase, r.modelo_version,
                   r.generado_en, e.nombre_en
            FROM recomendacion r LEFT JOIN ejercicio e ON e.id = r.ejercicio_id
            WHERE r.usuario_id = %s AND r.fecha = %s
            ORDER BY r.id
            """,
            (self.user_id, day),
        )
        if not rows:
            return None
        status = next((r["clase"] for r in rows if r["tipo"] == "estado"), None)
        fatigue = next((r["valor_num"] for r in rows if r["tipo"] == "fatiga"), None)
        loads = [r for r in rows if r["tipo"] == "carga"]
        last = self._last_top_sets([r["ejercicio_id"] for r in loads], day)
        return {
            "fecha": day,
            "origen": "la que vio la persona en la pantalla Hoy",
            "estado": status,
            "fatiga": None if fatigue is None else round(fatigue, 1),
            "cargas": [
                {
                    "ejercicio": r["nombre_en"],
                    "carga_sugerida_kg": _round(r["valor_num"], 2),
                    "ultima_sesion": last.get(r["ejercicio_id"]),
                }
                for r in loads
            ],
            "version_modelo": rows[0]["modelo_version"],
            "generada_en": rows[0]["generado_en"],
        }

    def _last_top_sets(self, exercise_ids: list[int], before: dt.date) -> dict[int, dict[str, Any]]:
        """Last session (before ``before``) of each exercise: its top load, reps and RPE."""
        if not exercise_ids:
            return {}
        rows = fetch_all(
            self.conn,
            """
            SELECT DISTINCT ON (ejercicio_id) ejercicio_id, fecha, carga_efectiva_top::float8 AS carga,
                   reps_top, rpe_top::float8 AS rpe
            FROM rendimiento_ejercicio
            WHERE usuario_id = %s AND ejercicio_id = ANY(%s) AND fecha < %s
            ORDER BY ejercicio_id, fecha DESC, sesion_id DESC
            """,
            (self.user_id, exercise_ids, before),
        )
        return {
            r["ejercicio_id"]: {
                "fecha": r["fecha"],
                "carga_efectiva_top_kg": _round(r["carga"]),
                "reps": r["reps_top"],
                "rpe": _round(r["rpe"]),
            }
            for r in rows
        }

    # ------------------------------------------------------------------
    # get_history
    # ------------------------------------------------------------------

    def get_history(self, days: int | None = None, exercise: str | None = None) -> dict[str, Any]:
        days = _clamp(days, *HISTORY_DAYS)
        only = self.find_exercise(exercise).id if exercise else None
        sessions = repo.list_sessions(
            self.conn,
            self.user_id,
            date_from=self.today - dt.timedelta(days=days),
            date_to=self.today,
            limit=HISTORY_MAX_SESSIONS,
        )
        names = {x.id: _name(x) for x in self.exercises()}
        out = []
        for x in sessions:
            by_exercise: dict[int, list[str]] = {}
            for st in x.sets:
                if only is None or st.exercise_id == only:
                    by_exercise.setdefault(st.exercise_id, []).append(_set_text(st))
            if only is not None and not by_exercise:
                continue
            out.append(
                {
                    "fecha": x.date,
                    "dia_rutina": x.program_day,
                    "cuestionario": _questionnaire(x.questionnaire),
                    "dureza": HARDNESS.get(x.session_hardness) if x.session_hardness else None,
                    "duracion_min": x.duration_min,
                    "ejercicios": [
                        {"ejercicio": names.get(k, k), "series": v} for k, v in by_exercise.items()
                    ],
                }
            )
        return {
            "desde": self.today - dt.timedelta(days=days),
            "hasta": self.today,
            "sesiones": out,
            "nota": "Series: carga x reps @RPE; (calentamiento) no cuenta como serie efectiva.",
        }

    # ------------------------------------------------------------------
    # get_progress
    # ------------------------------------------------------------------

    def get_progress(self, exercise: str, days: int | None = None) -> dict[str, Any]:
        days = _clamp(days, *PROGRESS_DAYS)
        ex = self.find_exercise(exercise)
        progress = repo.get_progress(
            self.conn, self.user_id, ex.id, self.today - dt.timedelta(days=days), self.today
        )
        points = progress.points
        if not points:
            return {"ejercicio": _name(ex), "dias": days, "sesiones": 0, "puntos": []}

        def point(p: s.ProgressPoint) -> dict[str, Any]:
            return {
                "fecha": p.date,
                "e1rm_kg": p.e1rm,
                "carga_top_kg": p.top_load_kg,
                "reps_top": p.top_reps,
                "rpe_top": p.top_rpe,
                "series_efectivas": p.working_sets,
            }

        with_e1rm = [p for p in points if p.e1rm is not None]
        best = max(with_e1rm, key=lambda p: p.e1rm or 0) if with_e1rm else None
        first, last = points[0], points[-1]
        change = (
            round(last.e1rm - first.e1rm, 1) if last.e1rm is not None and first.e1rm is not None else None
        )
        return {
            "ejercicio": _name(ex),
            "dias": days,
            "sesiones": len(points),
            "primera": point(first),
            "ultima": point(last),
            "cambio_e1rm_kg": change,
            "mejor_e1rm": None if best is None else {"fecha": best.date, "e1rm_kg": best.e1rm},
            "ultimas_sesiones": [point(p) for p in points[-PROGRESS_MAX_POINTS:]],
            "nota": "Cargas efectivas (en dominadas, peso corporal + lastre).",
        }

    # ------------------------------------------------------------------
    # Exercise names
    # ------------------------------------------------------------------

    def exercises(self) -> list[s.Exercise]:
        if self._exercises is None:
            self._exercises = repo.list_exercises(self.conn)
        return self._exercises

    def find_exercise(self, query: str) -> s.Exercise:
        """Exercise from a free name, in Spanish or English ("press banca", "squat"). Among several
        matches, the ones the user has done win."""
        query = (query or "").strip()
        catalog = self.exercises()
        if query.isdigit():
            found = [x for x in catalog if x.id == int(query)]
            if found:
                return found[0]
        exact = [x for x in catalog if normalize(query) in (normalize(x.name), normalize(x.name_en or ""))]
        if exact:
            return exact[0]
        words = set(tokenize(query))
        if not words:
            raise ToolError(f"Indica el nombre del ejercicio (recibido: {query!r}).")
        matches = [
            x for x in catalog if words <= set(tokenize(x.name)) or words <= set(tokenize(x.name_en or ""))
        ]
        if not matches:  # partial: most words in common
            scored = [(len(words & set(tokenize(f"{x.name} {x.name_en or ''}"))), x) for x in catalog]
            top = max(n for n, _ in scored)
            matches = [x for n, x in scored if top and n == top]
        if len(matches) > 1:
            done = self._done_exercise_ids([x.id for x in matches])
            matches = [x for x in matches if x.id in done] or matches
        if len(matches) == 1:
            return matches[0]
        if not matches:
            raise ToolError(f"No hay ningún ejercicio llamado {query!r} en el catálogo de TrAIn.")
        options = ", ".join(_name(x) for x in matches[:8])
        raise ToolError(f"{query!r} puede ser varios ejercicios: {options}. Pregunta cuál o usa el nombre.")

    def _done_exercise_ids(self, ids: list[int]) -> set[int]:
        rows = fetch_all(
            self.conn,
            "SELECT DISTINCT ejercicio_id FROM rendimiento_ejercicio "
            "WHERE usuario_id = %s AND ejercicio_id = ANY(%s)",
            (self.user_id, ids),
        )
        return {r["ejercicio_id"] for r in rows}


def _name(exercise: s.Exercise) -> str:
    """English name (the app is in English), Spanish if the catalog has none."""
    return exercise.name_en or exercise.name


def _parse_date(value: str | None) -> dt.date | None:
    if not value:
        return None
    try:
        return dt.date.fromisoformat(str(value)[:10])
    except ValueError as exc:
        raise ToolError(f"Fecha no válida: {value!r} (usa YYYY-MM-DD).") from exc


def _clamp(value: Any, default: int, low: int, high: int) -> int:
    try:
        number = int(value) if value is not None else default
    except (TypeError, ValueError):
        number = default
    return max(low, min(high, number))


def _round(value: float | None, digits: int = 1) -> float | None:
    return None if value is None else round(value, digits)


def _kg(value: float) -> str:
    return f"{value:g} kg"


def _set_text(st: s.SetOut) -> str:
    """One set as text: ``80 kg x 8 @8.5``, ``+10 kg x 6``, ``asistencia 20 kg x 8``, ``45 s``."""
    parts = []
    if st.load_kg is not None:
        parts.append(_kg(st.load_kg))
    if st.added_kg is not None:
        parts.append(f"+{_kg(st.added_kg)}")
    if st.assistance_kg is not None:
        parts.append(f"asistencia {_kg(st.assistance_kg)}")
    text = " ".join(parts)
    if st.reps is not None:
        text = f"{text} x {st.reps}" if text else f"{st.reps} reps"
    if st.duration_s is not None:
        text = f"{text} {st.duration_s} s".strip()
    if st.distance_m is not None:
        text = f"{text} {st.distance_m:g} m".strip()
    if st.rpe is not None:
        text += f" @{st.rpe:g}"
    if st.type == "calentamiento":
        text += " (calentamiento)"
    elif st.type != "efectiva":
        text += f" ({st.type})"
    if not st.completed:
        text += " (no completada)"
    return text or "serie sin datos"


def _questionnaire(q: s.Questionnaire | None) -> dict[str, Any] | None:
    if q is None:
        return None
    out = {
        "sueno": SLEEP.get(q.sleep) if q.sleep else None,
        "cuerpo": BODY.get(q.body) if q.body else None,
        "energia": ENERGY.get(q.energy) if q.energy else None,
        "otro_deporte_ayer": EXTRA.get(q.extra_activity) if q.extra_activity is not None else None,
        "dolor": q.pain,
    }
    return {k: v for k, v in out.items() if v is not None}
