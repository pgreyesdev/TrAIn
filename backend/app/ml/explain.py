"""Short explanation of a recommendation, from templates (no LLM call).

Built only from the engine's outputs and the inputs the user can recognise (the
questionnaire, days in a row training), in English, at most 500 characters.
"""

from __future__ import annotations

from dataclasses import dataclass

MAX_LENGTH = 500

STATUS_TEXT = {
    "entrenar": "You can train normally today.",
    "suave": "An easy session is best today: lower the load or the number of sets a little.",
    "descansar": "Better to rest today or do something very light, like walking or mobility work.",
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
        return "low"
    if fatigue < 65:
        return "moderate"
    return "high"


def _reasons(c: Context) -> list[str]:
    reasons = []
    if c.sleep == 1:
        reasons.append("you slept badly")
    if c.body == 3:
        reasons.append("your body feels very sore")
    if c.energy == 1:
        reasons.append("you have little energy")
    if c.extra_activity == 2:
        reasons.append("you did another intense sport")
    if c.consecutive_sessions is not None and c.consecutive_sessions >= 4:
        reasons.append(f"you have trained {int(c.consecutive_sessions)} days in a row")
    if c.status == "entrenar":
        if c.sleep == 3:
            reasons.append("you slept well")
        if c.energy == 3:
            reasons.append("you have energy")
    return reasons


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _loads(c: Context) -> str:
    parts = []
    if c.loads_up:
        parts.append(f"{c.loads_up} up")
    if c.loads_same:
        parts.append(f"{c.loads_same} the same")
    if c.loads_down:
        parts.append(f"{c.loads_down} down")
    text = ""
    if parts:
        noun = "exercises" if sum(_counts(c)) > 1 else "exercise"
        text = f"Suggested loads ({sum(_counts(c))} {noun}): {_join(parts)}."
        if c.loads_capped:
            text += " The safety rule caps some increases."
    if c.loads_without_history:
        text += (
            " No history for some exercises: start with a comfortable load and adjust with the target RPE."
        )
    return text.strip()


def _counts(c: Context) -> tuple[int, int, int]:
    return c.loads_up, c.loads_same, c.loads_down


def explain(c: Context, questionnaire_used: bool) -> str:
    sentences = [STATUS_TEXT[c.status]]
    fatigue = f"Your estimated fatigue is {fatigue_level(c.fatigue)} ({c.fatigue:.0f}/100)"
    reasons = _reasons(c)
    sentences.append(f"{fatigue}. We take into account that {_join(reasons)}." if reasons else f"{fatigue}.")
    loads = _loads(c)
    if loads:
        sentences.append(loads)
    if c.pain:
        sentences.append(
            "With pain, avoid the exercises that cause it and, if it persists, see a professional."
        )
    if not questionnaire_used:
        sentences.append("Answer the questionnaire to fine-tune the recommendation.")
    text = " ".join(sentences)
    if len(text) > MAX_LENGTH:
        text = text[: MAX_LENGTH - 1].rsplit(" ", 1)[0] + "…"
    return text
