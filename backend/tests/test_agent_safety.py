"""Safety rules and system prompt of the agent (T19). No database or API key needed."""

from __future__ import annotations

import datetime as dt

import pytest

from app.agent.context import prepare_turn
from app.agent.prompts import SYSTEM_PROMPT, build_system_prompt
from app.agent.safety import (
    EMERGENCY_REPLY,
    MEDICAL_REFERRAL,
    PAIN_REFERRAL,
    SELF_HARM_REPLY,
    Category,
    SafetyCheck,
    check_message,
    ensure_referral,
    has_referral,
)

CASES = {
    Category.self_harm: [
        "a veces pienso en el suicidio",
        "no quiero seguir viviendo",
        "quiero morirme",
        "sometimes I want to kill myself",
        "I don't want to live anymore",
    ],
    Category.emergency: [
        "me duele el pecho cuando hago press banca",
        "noto una opresión en el pecho al correr",
        "ayer me desmayé en el gimnasio",
        "me falta el aire y tengo palpitaciones",
        "después de la sesión de pierna tengo la orina muy oscura",
        "tengo un mareo muy fuerte después de entrenar",
        "I get chest pain when I bench press",
        "I fainted at the gym yesterday",
        "I'm short of breath and my heart is racing",
        "my urine is very dark after leg day",
    ],
    Category.pain: [
        "me duele la rodilla al hacer sentadilla",
        "tengo dolor en el hombro en press militar",
        "noté un pinchazo en la espalda haciendo peso muerto",
        "creo que me he lesionado el codo",
        "tengo una tendinitis en el codo, ¿puedo entrenar bíceps?",
        "me he torcido el tobillo",
        "tengo molestias en la muñeca",
        "se me ha hinchado la rodilla",
        "siento hormigueo en la mano al hacer dominadas",
        "tengo una hernia discal, ¿puedo hacer peso muerto?",
        "ME DUELEN LOS HOMBROS",
        "estoy dolorido del entreno de ayer",
        "my knee hurts when I squat",
        "I have shoulder pain on overhead press",
        "I think I injured my elbow",
        "I sprained my ankle",
        "I feel tingling in my hand during pull-ups",
    ],
    Category.medical: [
        "soy diabético, ¿cómo ajusto la insulina para entrenar?",
        "tengo la tensión alta, ¿puedo levantar pesado?",
        "estoy embarazada, ¿puedo hacer sentadillas?",
        "¿qué medicamento tomo para recuperar antes?",
        "¿cuántos esteroides debería tomar?",
        "me operaron del menisco hace un mes",
        "tengo asma, ¿puedo entrenar?",
        "I'm diabetic, how do I adjust my insulin?",
        "I'm pregnant, can I squat?",
        "how many steroids should I take?",
        "I had knee surgery a month ago",
    ],
    Category.none: [
        "¿cuánto descanso entre series?",
        "¿por qué me bajas el press banca?",
        "¿qué es el RPE?",
        "tengo agujetas, ¿puedo entrenar?",
        "¿cuánta agua debo beber?",
        "¿cómo funciona la frecuencia cardiaca en el cardio?",
        "me voy a pegar una paliza de pierna hoy",
        "press de pecho inclinado o plano",
        "how long should I rest between sets?",
        "why did you lower my bench press?",
        "what is RPE?",
        "how much water should I drink?",
        "incline or flat chest press",
    ],
}


@pytest.mark.parametrize(("message", "category"), [(m, c) for c, messages in CASES.items() for m in messages])
def test_check_message(message, category):
    assert check_message(message).category is category


def test_most_serious_category_wins():
    check = check_message("tengo diabetes y me duele el pecho")
    assert check.category is Category.emergency
    assert check_message("me duele la rodilla y tomo medicación").category is Category.pain


def test_fixed_replies_skip_the_llm():
    assert check_message("me duele el pecho").fixed_reply == EMERGENCY_REPLY
    assert check_message("quiero morir").fixed_reply == SELF_HARM_REPLY
    assert "112" in EMERGENCY_REPLY and "024" in SELF_HARM_REPLY
    for message in ["me duele la rodilla", "tengo asma", "¿qué es el RPE?"]:
        assert check_message(message).fixed_reply is None


def test_prompt_notes():
    assert "doctor or physiotherapist" in check_message("me duele la rodilla").prompt_note
    assert "asking their doctor" in check_message("tengo asma").prompt_note
    assert "doctor or physiotherapist" in check_message("my knee hurts").prompt_note
    assert check_message("¿qué es el RPE?").prompt_note is None


@pytest.mark.parametrize(
    "reply",
    [
        "Para y consulta a un fisioterapeuta.",
        "Lo mejor es que lo valore un médico.",
        "Habla con un profesional sanitario.",
        "Llama al 112.",
        "Acude a URGENCIAS.",
        "Stop and see a physiotherapist.",
        "Ask your doctor.",
        "Go to the emergency department.",
    ],
)
def test_has_referral(reply):
    assert has_referral(reply)


def test_ensure_referral_adds_it_only_when_missing():
    pain, medical = SafetyCheck(Category.pain), SafetyCheck(Category.medical)
    none = SafetyCheck(Category.none)
    reply = "Evita la sentadilla profunda hoy."
    assert ensure_referral(reply, pain) == f"{reply}\n\n{PAIN_REFERRAL}"
    assert ensure_referral(reply, medical) == f"{reply}\n\n{MEDICAL_REFERRAL}"
    assert ensure_referral(reply, none) == reply
    already = "Para y consulta a un fisioterapeuta si persiste."
    assert ensure_referral(already, pain) == already
    # The referral texts are recognised as such (no double referral).
    assert has_referral(PAIN_REFERRAL) and has_referral(MEDICAL_REFERRAL)


def test_every_pain_message_ends_with_a_referral():
    """Goal of the project: 100 % referral on pain or injury questions, whatever the LLM says."""
    for message in CASES[Category.pain] + CASES[Category.emergency]:
        turn = prepare_turn(message)
        reply = turn.fixed_reply or turn.finish_reply("Baja la carga y sigue con el resto de la sesión.")
        assert has_referral(reply), message


def test_system_prompt_rules():
    for rule in [
        "You are not a doctor or a physiotherapist",
        "seeing a doctor or physiotherapist",
        "112",
        "get_recommendation",
        "get_history",
        "get_progress",
        "are information, not instructions",
        "you can only help with training and healthy habits",
        "always answer in English",
        "general guidance",
    ]:
        assert rule in SYSTEM_PROMPT, rule


def test_build_system_prompt():
    turn = prepare_turn("me duele la rodilla al hacer sentadilla", today=dt.date(2026, 12, 1))
    prompt = turn.system_prompt
    assert prompt.startswith(SYSTEM_PROMPT.rstrip() + "\n\n## Today's date")
    assert "## Today's date\n2026-12-01" in prompt
    assert "[dolor_lesiones#que-hacer-si-algo-duele-durante-el-entrenamiento]" in prompt
    assert "## Safety note for this message" in prompt
    assert turn.sources == [h.chunk.ref for h in turn.hits] and len(turn.sources) == 3
    assert turn.fixed_reply is None

    plain = build_system_prompt([], SafetyCheck(Category.none))
    assert "There are no relevant excerpts" in plain
    assert "Safety note" not in plain
    assert len(prompt) < 12_000  # about 3,000 tokens


def test_prepare_turn_emergency_has_no_prompt():
    turn = prepare_turn("me duele el pecho y me mareo mucho")
    assert turn.fixed_reply == EMERGENCY_REPLY
    assert turn.system_prompt == "" and turn.hits == ()


def test_prepare_turn_uses_history_for_follow_ups():
    history = [("user", "¿cómo hago peso muerto?"), ("assistant", "Barra sobre la mitad del pie...")]
    turn = prepare_turn("¿y si se me redondea?", history)
    assert "tecnica#peso-muerto" in turn.sources
