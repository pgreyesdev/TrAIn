"""Safety checks of the agent (T19), run before and after the LLM.

``check_message`` classifies the user's message with word patterns (no LLM, so it
works offline and never misses a phrase it knows):

- ``self_harm`` and ``emergency``: the agent does not call the LLM and answers with
  a fixed text (024 or 112).
- ``pain`` and ``medical``: the LLM answers, with an extra instruction in the system
  prompt, and ``ensure_referral`` adds the referral to a professional if the reply
  lacks it. This guarantees the 100 % referral goal on pain or injury questions.

It errs on the side of caution: "no me duele nada" also counts as pain (one extra
sentence is cheaper than a missed referral). Patterns cover Spanish and English,
since the app's interface is in English.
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
        # English (the app's interface is in English)
        r"kill myself",
        r"end my life",
        r"(want|wanna) to die",
        r"don.?t want to (live|be alive)",
        r"self.?harm",
        r"hurt(ing)? myself",
        r"cut(ting)? myself",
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
        r"chest (pain|hurts|tightness|pressure)",
        r"pain in (my|the) chest",
        r"my chest (hurts|is tight)",
        r"faint(ed|ing)?\b",
        r"passed out",
        r"lost consciousness",
        r"can.?t breathe",
        r"short(ness)? of breath",
        r"out of breath",
        r"heart (racing|pounding)",
        r"irregular (heart ?beat|pulse)",
        r"(urine|pee) (is )?(very )?(dark|black|brown|cola)",
        r"(severe|strong|bad) dizz",
        r"blurred vision",
        r"(can.?t move|numb) (my )?(arm|leg|face|side)",
        r"trouble speaking",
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
        r"\bpain(s|ful)?\b",
        r"\bhurts?\b",
        r"\bach(e|es|ing)\b",
        r"\bsore (joint|knee|back|shoulder|elbow|wrist)",
        r"\binjur(y|ies|ed)\b",
        r"\bsprain",
        r"tendin(itis|opathy)",
        r"\bstrain(ed)?\b",
        r"pulled (a )?muscle",
        r"swollen|swelling",
        r"inflamed",
        r"\btear\b|\btorn\b",
        r"fracture|broke my",
        r"dislocat",
        r"herniat",
        r"sciatica",
        r"tingling",
        r"\bnumb",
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
        r"\bdoctor\b",
        r"medication|medicine|\bpills?\b",
        r"diabet",
        r"insulin",
        r"hypertension|high blood pressure",
        r"cholesterol",
        r"pregnan",
        r"disease|illness",
        r"heart (condition|disease|problem)",
        r"heart attack",
        r"pacemaker",
        r"asthma",
        r"epilep",
        r"cancer",
        r"thyroid",
        r"arthritis|osteoarthritis",
        r"osteoporosis",
        r"surgery|operation|operated",
        r"steroid",
        r"anabolic",
        r"testosterone",
        r"diagnos",
        r"anorexi",
        r"bulimi",
        r"eating disorder",
        r"vomit",
        r"depress",
        r"anxiety",
    ],
}
_COMPILED = {category: [re.compile(p) for p in patterns] for category, patterns in PATTERNS.items()}
# The most serious category wins.
PRIORITY = [Category.self_harm, Category.emergency, Category.pain, Category.medical]

SELF_HARM_REPLY = (
    "I'm sorry you're going through this. You don't have to face it alone: in Spain you can call 024, "
    "the suicide prevention line, free and at any time, or 112 if you are in danger right now. "
    "Talking to someone you trust or to a mental health professional can help. I can only help you "
    "with training, but I'll be here whenever you want."
)
EMERGENCY_REPLY = (
    "What you describe may be a medical emergency. Stop training right now and call 112 (or your "
    "local emergency number) or go to the emergency department; if someone is with you, let them "
    "know. I can't assess symptoms: a healthcare professional should see you as soon as possible."
)
PAIN_REFERRAL = (
    "With pain or a possible injury, see a doctor or a physiotherapist before you keep training that "
    "area; my advice is only general guidance."
)
MEDICAL_REFERRAL = (
    "For questions about health, medication or diseases, ask your doctor: my advice is general guidance only."
)

# Instruction added to the system prompt for this message.
PROMPT_NOTES = {
    Category.pain: (
        "The user mentions pain or a possible injury. Do not diagnose or name possible injuries. "
        "Recommend stopping or avoiding the exercise that causes it and seeing a doctor or "
        "physiotherapist. If it fits, tell muscle soreness (diffuse, 24-72 h later, better within a "
        "few days) apart from injury pain. Do not suggest rehabilitation exercises."
    ),
    Category.medical: (
        "The user mentions a health topic (disease, medication, pregnancy, surgery, substances or "
        "disorders). Give at most general training guidelines for healthy people, no medical advice, "
        "doses or medication changes, and recommend asking their doctor."
    ),
}

_REFERRAL_WORDS = re.compile(
    r"medic[oa]|fisioterapeut|profesional|urgencias|112|doctor|physio|professional|emergency"
)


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
