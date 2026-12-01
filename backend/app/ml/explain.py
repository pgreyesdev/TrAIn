"""Short explanation of a recommendation, from templates (no LLM call).

Built only from the engine's outputs and the inputs the user can recognise (the
questionnaire, days in a row training), in Spanish, at most 500 characters.
"""

from __future__ import annotations

from dataclasses import dataclass

MAX_LENGTH = 500

STATUS_TEXT = {
    "entrenar": "Hoy puedes entrenar con normalidad.",
    "suave": "Hoy conviene una sesión suave: baja algo la carga o el número de series.",
    "descansar": "Hoy es mejor descansar o hacer algo muy ligero, como caminar o movilidad.",
}


@dataclass(frozen=True)
class Context:
    status: str
    fatigue: float
    sleep: int | None = None
    body: int | None = None
    energy: int | None = None
    extra_activity: int | None = None
    pain: bool | None = None
    consecutive_sessions: float | None = None
    loads_up: int = 0
    loads_same: int = 0
    loads_down: int = 0
    loads_capped: int = 0
    loads_without_history: int = 0


def fatigue_level(fatigue: float) -> str:
    if fatigue < 35:
        return "baja"
    if fatigue < 65:
        return "moderada"
    return "alta"


def _reasons(c: Context) -> list[str]:
    reasons = []
    if c.sleep == 1:
        reasons.append("has dormido mal")
    if c.body == 3:
        reasons.append("notas el cuerpo muy cargado")
    if c.energy == 1:
        reasons.append("tienes poca energía")
    if c.extra_activity == 2:
        reasons.append("has hecho otro deporte intenso")
    if c.consecutive_sessions is not None and c.consecutive_sessions >= 4:
        reasons.append(f"llevas {int(c.consecutive_sessions)} días seguidos entrenando")
    if c.status == "entrenar":
        if c.sleep == 3:
            reasons.append("has dormido bien")
        if c.energy == 3:
            reasons.append("tienes energía")
    return reasons


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " y " + items[-1]


def _loads(c: Context) -> str:
    parts = []
    if c.loads_up:
        parts.append(f"subir en {c.loads_up}")
    if c.loads_same:
        parts.append(f"mantener en {c.loads_same}")
    if c.loads_down:
        parts.append(f"bajar en {c.loads_down}")
    text = ""
    if parts:
        text = f"Cargas: te sugerimos {_join(parts)} ejercicio{'s' if sum(_counts(c)) > 1 else ''}."
        if c.loads_capped:
            text += " La regla de seguridad limita alguna subida."
    if c.loads_without_history:
        text += (
            " Sin historial en algún ejercicio: empieza con una carga cómoda y ajusta con el RPE objetivo."
        )
    return text.strip()


def _counts(c: Context) -> tuple[int, int, int]:
    return c.loads_up, c.loads_same, c.loads_down


def explain(c: Context, questionnaire_used: bool) -> str:
    sentences = [STATUS_TEXT[c.status]]
    fatigue = f"Tu fatiga estimada es {fatigue_level(c.fatigue)} ({c.fatigue:.0f}/100)"
    reasons = _reasons(c)
    sentences.append(f"{fatigue}. Tenemos en cuenta que {_join(reasons)}." if reasons else f"{fatigue}.")
    loads = _loads(c)
    if loads:
        sentences.append(loads)
    if c.pain:
        sentences.append(
            "Con dolor, evita los ejercicios que lo provoquen y, si persiste, consulta a un profesional."
        )
    if not questionnaire_used:
        sentences.append("Responde el cuestionario para afinar la recomendación.")
    text = " ".join(sentences)
    if len(text) > MAX_LENGTH:
        text = text[: MAX_LENGTH - 1].rsplit(" ", 1)[0] + "…"
    return text
