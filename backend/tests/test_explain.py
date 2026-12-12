"""Templated explanation of a recommendation (no LLM)."""

from app.ml.explain import MAX_LENGTH, Context, explain, fatigue_level


def test_normal_day() -> None:
    text = explain(Context("entrenar", 28.0, sleep=3, body=1, energy=3, loads_up=3, loads_same=1), True)
    assert text == (
        "You can train normally today. Your estimated fatigue is low (28/100). We take into account that you "
        "slept well and you have energy. Suggested loads (4 exercises): 3 up and 1 the same."
    )


def test_tired_day_with_pain() -> None:
    c = Context(
        "suave", 70.0, sleep=1, body=3, pain=True, consecutive_sessions=5, loads_down=2, loads_capped=1
    )
    text = explain(c, True)
    assert text.startswith("An easy session is best today")
    assert "you slept badly, your body feels very sore and you have trained 5 days in a row" in text
    assert "(2 exercises): 2 down." in text and "safety rule" in text
    assert "see a professional" in text and "questionnaire" not in text


def test_without_questionnaire_or_history() -> None:
    text = explain(Context("descansar", 50.0, loads_without_history=4), False)
    assert "moderate (50/100)." in text and "No history" in text
    assert text.endswith("Answer the questionnaire to fine-tune the recommendation.")
    assert fatigue_level(34.9) == "low" and fatigue_level(65) == "high"
    assert len(explain(Context("suave", 99.0, sleep=1, body=3, energy=1, extra_activity=2, pain=True,
                               consecutive_sessions=6, loads_up=1, loads_same=1, loads_down=1, loads_capped=1,
                               loads_without_history=1), False)) <= MAX_LENGTH  # fmt: skip
