"""Templated explanation of a recommendation (no LLM)."""

from app.ml.explain import MAX_LENGTH, Context, explain, fatigue_level


def test_normal_day() -> None:
    text = explain(Context("entrenar", 28.0, sleep=3, body=1, energy=3, loads_up=3, loads_same=1), True)
    assert text == (
        "Hoy puedes entrenar con normalidad. Tu fatiga estimada es baja (28/100). Tenemos en cuenta que has "
        "dormido bien y tienes energía. Cargas: te sugerimos subir en 3 y mantener en 1 ejercicios."
    )


def test_tired_day_with_pain() -> None:
    c = Context(
        "suave", 70.0, sleep=1, body=3, pain=True, consecutive_sessions=5, loads_down=2, loads_capped=1
    )
    text = explain(c, True)
    assert text.startswith("Hoy conviene una sesión suave")
    assert "has dormido mal, notas el cuerpo muy cargado y llevas 5 días seguidos" in text
    assert "bajar en 2 ejercicios" in text and "regla de seguridad" in text
    assert "consulta a un profesional" in text and "cuestionario" not in text


def test_without_questionnaire_or_history() -> None:
    text = explain(Context("descansar", 50.0, loads_without_history=4), False)
    assert "moderada (50/100)." in text and "Sin historial" in text
    assert text.endswith("Responde el cuestionario para afinar la recomendación.")
    assert fatigue_level(34.9) == "baja" and fatigue_level(65) == "alta"
    assert len(explain(Context("suave", 99.0, sleep=1, body=3, energy=1, extra_activity=2, pain=True,
                               consecutive_sessions=6, loads_up=1, loads_same=1, loads_down=1, loads_capped=1,
                               loads_without_history=1), False)) <= MAX_LENGTH  # fmt: skip
