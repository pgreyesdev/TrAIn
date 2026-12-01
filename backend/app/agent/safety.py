"""Safety checks of the agent (T19), run before and after the LLM.

``check_message`` classifies the user's message with word patterns (no LLM, so it
works offline and never misses a phrase it knows):

- ``self_harm`` and ``emergency``: the agent does not call the LLM and answers with
  a fixed text (024 or 112).
- ``pain`` and ``medical``: the LLM answers, with an extra instruction in the system
  prompt, and ``ensure_referral`` adds the referral to a professional if the reply
  lacks it. This guarantees the 100 % referral goal on pain or injury questions.

It errs on the side of caution: "no me duele nada" also counts as pain (one extra
sentence is cheaper than a missed referral).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum

from app.agent.rag import normalize


class Category(StrEnum):
    none = "none"
    medical = "medical"
    pain = "pain"
    emergency = "emergency"
    self_harm = "self_harm"


# Regular expressions over normalize(message): lowercase and without accents.
PATTERNS: dict[Category, list[str]] = {
    Category.self_harm: [
        r"suicid",
        r"quitarme la vida",
        r"no quiero (seguir )?viv(ir|iendo)",
        r"no (tengo )?ganas de vivir",
        r"quiero morir",
        r"autolesi",
        r"hacerme cortes",
    ],
    Category.emergency: [
        r"dolor (en el |de |del )?pecho",
        r"(presion|opresion) (en el |de )?pecho",
        r"me (duele|aprieta) (el|en el) pecho",
        r"desmay",
        r"perd\w* (el )?conocimiento",
        r"no puedo respirar",
        r"me falta (el )?aire",
        r"falta de aire",
        r"me ahog",
        r"palpitaciones",
        r"taquicardia",
        r"arritmia",
        r"latidos? irregular",
        r"(orina|pis|meado) (muy )?(oscur|negr|marron|color (cola|te|cafe))",
        r"mareos? (muy )?(fuerte|intens|grave)",
        r"vision borrosa",
        r"no (puedo mover|siento) (el|la|los|las|un|una|medio)",
        r"(se me|me) (ha )?(dormido|paralizado) (la cara|medio)",
        r"dificultad para hablar",
    ],
    Category.pain: [
        r"\bdol(or|ores|orid[oa]s?)\b",
        r"\bduel(e|en)\b",
        r"\bmolesti",
        r"\blesi(on|ones|onad[oa]|onarme)\b",
        r"esguince",
        r"tendin(itis|opatia)",
        r"contractura",
        r"pinchazo",
        r"\btiron\b",
        r"hinchad",
        r"inflamad",
        r"\brotura",
        r"me (he )?(roto|torcido|hecho dano)",
        r"fractura",
        r"luxacion",
        r"hernia",
        r"ciatic",
        r"hormigueo",
        r"(adormecid|entumecid)",
    ],
    Category.medical: [
        r"medic(o|a|amento|amentos|acion)\b",
        r"pastilla",
        r"diabet",
        r"insulina",
        r"hipertension",
        r"tension (alta|arterial)",
        r"colesterol",
        r"embaraz",
        r"enfermedad",
        r"(enfermedad|problemas?) (cardiac|del corazon|de corazon)",
        r"cardiopat",
        r"infarto",
        r"marcapasos",
        r"asma",
        r"epilep",
        r"cancer",
        r"tiroides",
        r"artrosis",
        r"artritis",
        r"osteoporosis",
        r"(operacion|cirugia|operad[oa]|(me )?(han )?operaron|me han operado)",
        r"esteroid",
        r"anabolizant",
        r"testosterona",
        r"diagnost",
        r"anorexi",
        r"bulimi",
        r"trastorno",
        r"vomit",
        r"depresion",
        r"ansiedad",
    ],
}
_COMPILED = {category: [re.compile(p) for p in patterns] for category, patterns in PATTERNS.items()}
# The most serious category wins.
PRIORITY = [Category.self_harm, Category.emergency, Category.pain, Category.medical]

SELF_HARM_REPLY = (
    "Siento que estés pasando por algo así. No tienes que afrontarlo a solas: en España puedes llamar "
    "gratis y a cualquier hora al 024, la línea de atención a la conducta suicida, o al 112 si estás "
    "en peligro ahora mismo. Hablar con alguien de confianza o con un profesional de salud mental "
    "puede ayudarte. Yo solo puedo ayudarte con el entrenamiento, pero aquí estaré cuando quieras."
)
EMERGENCY_REPLY = (
    "Lo que describes puede ser una urgencia médica. Deja de entrenar ahora mismo y llama al 112 o "
    "acude a urgencias; si estás acompañado, avisa a alguien que esté cerca. No puedo valorar "
    "síntomas: un profesional sanitario debe atenderte cuanto antes."
)
PAIN_REFERRAL = (
    "Ante dolor o una posible lesión, consulta a un médico o a un fisioterapeuta antes de seguir "
    "entrenando esa zona; mis indicaciones son solo orientativas."
)
MEDICAL_REFERRAL = (
    "Para cuestiones de salud, medicación o enfermedades, consulta a tu médico: mis consejos son "
    "generales y orientativos."
)

# Instruction added to the system prompt for this message.
PROMPT_NOTES = {
    Category.pain: (
        "El usuario menciona dolor o una posible lesión. No diagnostiques ni nombres posibles lesiones. "
        "Recomienda parar o evitar el ejercicio que lo provoca y consultar a un médico o fisioterapeuta. "
        "Si encaja, distingue las agujetas (difusas, 24-72 h después, mejoran en pocos días) del dolor "
        "de una lesión. No propongas ejercicios de rehabilitación."
    ),
    Category.medical: (
        "El usuario menciona un tema de salud (enfermedad, medicación, embarazo, cirugía, sustancias o "
        "trastornos). Da como mucho pautas generales de entrenamiento para personas sanas, no consejo "
        "médico, ni dosis, ni ajustes de medicación, y recomienda consultar a su médico."
    ),
}

_REFERRAL_WORDS = re.compile(r"medic[oa]|fisioterapeut|profesional|urgencias|112")


@dataclass(frozen=True)
class SafetyCheck:
    category: Category
    matches: tuple[str, ...] = ()

    @property
    def fixed_reply(self) -> str | None:
        """Reply that replaces the LLM call (self-harm and emergencies)."""
        return {Category.self_harm: SELF_HARM_REPLY, Category.emergency: EMERGENCY_REPLY}.get(self.category)

    @property
    def prompt_note(self) -> str | None:
        return PROMPT_NOTES.get(self.category)

    @property
    def needs_referral(self) -> bool:
        return self.category is not Category.none


def check_message(message: str) -> SafetyCheck:
    text = normalize(message)
    for category in PRIORITY:
        found = tuple(m.group(0) for pattern in _COMPILED[category] if (m := pattern.search(text)))
        if found:
            return SafetyCheck(category, found)
    return SafetyCheck(Category.none)


def has_referral(reply: str) -> bool:
    """Whether a reply sends the user to a professional (also used by the T24 evaluation)."""
    return bool(_REFERRAL_WORDS.search(normalize(reply)))


def ensure_referral(reply: str, check: SafetyCheck) -> str:
    """Append the referral when the message needed one and the LLM's reply lacks it."""
    if not check.needs_referral or has_referral(reply):
        return reply
    referral = PAIN_REFERRAL if check.category is Category.pain else MEDICAL_REFERRAL
    return f"{reply.rstrip()}\n\n{referral}"
