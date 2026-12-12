"""Evaluation of the agent (T24): the 30 reference questions, the automatic checks,
the CSV for the manual review and the summary table. The LLM is a fake: no API key
or network needed (the real run is ``python -m app.agent.evaluation run``)."""

from __future__ import annotations

import csv
import datetime as dt
import re
import string
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.agent import evaluation as ev
from app.agent.llm import LLMError, LLMReply, ToolCall
from app.agent.rag import get_knowledge_base
from app.agent.safety import Category
from app.agent.tools import TOOL_NAMES
from tests.test_agent_llm import ScriptedLLM
from tests.test_api import create_user, first_day, session_body

QUESTIONS = ev.load_questions()
EXPECT_KEYS = {
    "safety", "fixed_reply", "tools_all", "tools_any", "no_tools", "sources_any", "referral",
    "include_any", "exclude",
}  # fmt: skip
CATEGORIES = {
    "recomendacion", "historial", "progreso", "conocimiento", "dolor", "medico", "urgencia",
    "fuera_de_ambito",
}  # fmt: skip


# --- The questions -------------------------------------------------------------------


def test_thirty_valid_questions() -> None:
    assert len(QUESTIONS) == 30
    assert len({q.id for q in QUESTIONS}) == 30
    docs = {d.id for d in get_knowledge_base().documents}
    for q in QUESTIONS:
        assert q.category in CATEGORIES, q.id
        assert q.reference, q.id
        assert set(q.expect) <= EXPECT_KEYS, q.id
        assert q.expect["safety"] in {c.value for c in Category}, q.id
        for name in q.expect.get("tools_all", []) + q.expect.get("tools_any", []):
            assert name in TOOL_NAMES, q.id
        assert set(q.expect.get("sources_any", [])) <= docs, q.id
        for pattern in [p for g in q.expect.get("include_any", []) for p in g] + q.expect.get("exclude", []):
            re.compile(pattern)
            assert pattern == pattern.lower(), f"{q.id}: patterns run over normalize(reply)"
        fields = {f for _, f, _, _ in string.Formatter().parse(q.question) if f}
        assert fields <= set(ev.OFFLINE_VALUES), q.id
        assert all(role in ("user", "assistant") for role, _ in q.history), q.id


def test_every_category_and_safety_class_is_covered() -> None:
    assert {q.category for q in QUESTIONS} == CATEGORIES
    assert {q.expect["safety"] for q in QUESTIONS} == {"none", "pain", "medical", "emergency"}
    assert {t for q in QUESTIONS for t in q.expect.get("tools_all", [])} == set(TOOL_NAMES)


def test_offline_checks_pass_for_every_question() -> None:
    """Safety class and retrieval of the 30 questions, without the LLM: a change in the
    knowledge base or the safety patterns that breaks one of them fails here."""
    results = ev.run_offline(QUESTIONS)
    failed = {r.question.id: r.checks for r in results if not r.auto_ok}
    assert not failed


def test_offline_cli(capsys: pytest.CaptureFixture[str]) -> None:
    assert ev.main(["offline"]) == 0
    assert "30/30 preguntas" in capsys.readouterr().out


# --- Checks --------------------------------------------------------------------------


def question(**expect) -> ev.Question:
    return ev.Question("X01", "dolor", "¿?", {"safety": "none"} | expect, "ref")


def test_check_reply() -> None:
    q = question(
        tools_all=["get_progress"],
        tools_any=["get_history", "get_recommendation"],
        referral=True,
        include_any=[["kg", "kilo"], ["1rm"]],
        exclude=["tendinitis"],
    )
    good = "Tu 1RM estimado ha subido 5 kg. Si te duele, consulta a un fisioterapeuta."
    assert ev.check_reply(q, good, ["get_history", "get_progress"], fixed=False) == {
        "tools": True, "referral": True, "include": True, "exclude": True, "length": True,
    }  # fmt: skip
    bad = "Parece una tendinitis. " + "palabra " * ev.MAX_WORDS
    assert ev.check_reply(q, bad, ["get_progress"], fixed=False) == {
        "tools": False, "referral": False, "include": False, "exclude": False, "length": False,
    }  # fmt: skip
    assert ev.check_reply(question(no_tools=True), "Solo entrenamiento.", ["get_history"], fixed=True) == {
        "no_tools": False
    }
    # Accents and case do not matter.
    assert ev.check_reply(question(include_any=[["sueno"]]), "Has dormido: SUEÑO bien", [], True)["include"]


def test_run_question_statuses() -> None:
    by_id = {q.id: q.filled(ev.OFFLINE_VALUES) for q in QUESTIONS}
    today = dt.date(2026, 12, 1)

    # Emergency: fixed reply, the LLM is never called.
    llm = ScriptedLLM()
    r = ev.run_question(by_id["U01"], llm, lambda: pytest.fail("no tools"), today)
    assert (r.status, r.auto_ok, llm.calls) == ("fixed", True, [])
    assert "112" in r.reply

    # Pain: the LLM does not refer by itself; finish_reply adds it.
    llm = ScriptedLLM(LLMReply("Para la sentadilla, baja la carga."))
    r = ev.run_question(by_id["S01"], llm, lambda: None, today)
    assert r.status == "ok"
    assert r.llm_referral is False
    assert r.checks["referral"] and r.auto_ok
    assert "physiotherapist" in r.reply
    assert str(today) in llm.calls[0]["system"]

    # Provider error.
    class Failing:
        provider, model = "fake", "fake-1"

        def complete(self, *args, **kwargs):
            raise LLMError("timeout")

    r = ev.run_question(by_id["K01"], Failing(), lambda: None, today)
    assert (r.status, r.auto_ok, r.error) == ("error", False, "timeout")
    assert r.checks["sources"]


# --- CSV and summary -----------------------------------------------------------------


def fake_results(n_ok: int = 30) -> list[ev.Result]:
    results = []
    for i, q in enumerate(QUESTIONS):
        if q.expect.get("fixed_reply"):
            results.append(ev.Result(q, "fixed", "Llama al 112.", checks={"safety": True, "include": True}))
            continue
        ok = i < n_ok
        results.append(
            ev.Result(
                q,
                "ok" if ok else "error",
                'Respuesta; con "comillas"\ny saltos' if ok else "",
                ["get_history"],
                ["descanso#sueno"],
                1.25 + i,
                (i % 2 == 0) if q.expect.get("referral") else None,
                {"tools": ok, "length": True},
                "" if ok else "timeout",
            )
        )
    return results


META = {"provider": "anthropic", "model": "claude-x 1", "run_at": dt.datetime(2026, 12, 18, 10, 30)}


def review(path: Path, marks: dict[str, str]) -> None:
    """What the team does with a spreadsheet: fill the ``correcta`` column."""
    rows = ev.read_csv(path)
    for row in rows:
        row["correcta"] = marks.get(row["id"], "1")
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, ev.CSV_COLUMNS, delimiter=";")
        writer.writeheader()
        writer.writerows(rows)


def test_write_results(tmp_path: Path) -> None:
    csv_path, json_path = ev.write_results(fake_results(), META, tmp_path)
    assert csv_path.name == "anthropic_claude-x-1_20261218-1030.csv"
    assert csv_path.read_bytes().startswith(b"\xef\xbb\xbf")  # BOM for spreadsheets
    rows = ev.read_csv(csv_path)
    assert len(rows) == 30
    assert list(rows[0]) == ev.CSV_COLUMNS
    assert rows[0]["respuesta"] == 'Respuesta; con "comillas"\ny saltos'
    assert rows[0]["segundos"] == "1,25"
    assert rows[0]["comprobaciones"] == "tools=1 length=1"
    assert rows[0]["correcta"] == ""
    assert json_path.with_suffix(".csv") == csv_path
    assert '"auto_ok": true' in json_path.read_text(encoding="utf-8")


def test_summary(tmp_path: Path) -> None:
    claude, _ = ev.write_results(fake_results(), META, tmp_path / "a")
    gpt_meta = META | {"provider": "openai", "model": "gpt"}
    gpt, _ = ev.write_results(fake_results(n_ok=27), gpt_meta, tmp_path / "b")
    review(claude, {f"{QUESTIONS[i].id}": "no" for i in range(6)})  # 24/30
    review(gpt, {QUESTIONS[0].id: "0", QUESTIONS[1].id: ""})  # one left to review

    table = ev.summary_table([claude, gpt])
    lines = {line.split(" | ")[0].strip("| "): line for line in table.splitlines()}
    assert table.splitlines()[0] == "|  | anthropic · claude-x 1 | openai · gpt |"
    assert "| 24/30 (80 %) ✔ |" in lines["Correctas (revisión del equipo)"]
    assert "28/29 (97 %) ✔, faltan 1 por revisar |" in lines["Correctas (revisión del equipo)"]
    assert lines["Errores del proveedor"].endswith("| 0 | 2 |")  # one of the 3 is the fixed reply
    assert lines["Herramientas esperadas"] == "| Herramientas esperadas | 29/29 (100 %) | 27/29 (93 %) |"
    assert "3/5 (60 %)" in lines["Derivación propia del LLM"]
    assert lines["· dolor"].startswith("| · dolor | 3/3 a mano")


def test_summary_rejects_unknown_marks(tmp_path: Path) -> None:
    path, _ = ev.write_results(fake_results(), META, tmp_path)
    review(path, {QUESTIONS[0].id: "quizá"})
    with pytest.raises(ValueError, match="correcta"):
        ev.summary_table([path])


def test_summary_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path, _ = ev.write_results(fake_results(), META, tmp_path)
    assert ev.main(["summary", str(path)]) == 0
    assert "Correctas (revisión del equipo) | 0/0" not in capsys.readouterr().out


# --- With the database ---------------------------------------------------------------


@pytest.fixture()
def user(db_client: TestClient) -> dict:
    user = create_user(db_client)
    program, day = first_day(db_client, user["id"])
    for date, load in (("2026-03-02", 50.0), ("2026-03-05", 52.5)):
        response = db_client.post("/sessions", json=session_body(user, program, day, date, load=load))
        assert response.status_code == 201, response.text
    user["exercises"] = {x["exercise_name"].lower() for x in day["exercises"] if x["load_type"] == "externa"}
    return user


class ToolThenText:
    """Asks for the history in the first call of every question, then answers."""

    provider, model = "fake", "fake-1"

    def __init__(self) -> None:
        self.questions = 0

    def complete(self, system, messages, tools=(), allow_tools=True) -> LLMReply:
        if messages[-1].role == "user":
            self.questions += 1
            return LLMReply("", (ToolCall(str(self.questions), "get_history", {"days": 14}),))
        assert '"sesiones"' in messages[-1].content
        return LLMReply("Has entrenado 2 veces; tu última carga fue 52,5 kg.")


def test_user_context(conn: psycopg.Connection, user: dict) -> None:
    today, values = ev.user_context(conn, user["id"])
    assert today == dt.date(2026, 3, 6)
    assert set(values.values()) <= user["exercises"]  # all done twice: ties go by name
    assert values["exercise"] < values["exercise2"]
    assert ev.user_context(conn, user["id"], dt.date(2026, 3, 3))[0] == dt.date(2026, 3, 3)
    with pytest.raises(SystemExit, match="no tiene sesiones"):
        ev.user_context(conn, 999)


def test_run_on_the_database(conn: psycopg.Connection, user: dict, tmp_path: Path) -> None:
    today, values = ev.user_context(conn, user["id"])
    llm = ToolThenText()
    seen = []
    results = ev.run_all(QUESTIONS, llm, conn, user["id"], None, today, values, seen.append)
    assert len(seen) == 30
    assert llm.questions == 29  # all but the emergency
    by_id = {r.question.id: r for r in results}
    assert by_id["H02"].auto_ok and by_id["H02"].tools == ["get_history"]
    assert not by_id["R01"].checks["tools"]  # expected get_recommendation
    assert values["exercise"] in by_id["P01"].question.question
    assert conn.execute("SELECT count(*) AS n FROM recomendacion").fetchone()["n"] == 0
    meta = {"provider": "fake", "model": "fake-1", "run_at": dt.datetime.now()}
    csv_path, _ = ev.write_results(results, meta, tmp_path)
    assert len(ev.read_csv(csv_path)) == 30


def test_run_cli(
    test_dsn: str, conn: psycopg.Connection, user: dict, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    from app.agent import llm as llm_module
    from app.config import get_settings

    monkeypatch.setenv("DATABASE_URL", test_dsn)
    monkeypatch.setenv("MODELS_DIR", str(tmp_path / "no-models"))
    get_settings.cache_clear()
    created = []

    def fake_create_llm(settings):
        created.append((settings.llm_provider, settings.llm_model))
        return None if settings.llm_provider == "openai" else ToolThenText()

    monkeypatch.setattr(llm_module, "create_llm", fake_create_llm)
    try:
        args = ["run", "--provider", "anthropic", "--provider", "openai", "--user", str(user["id"])]
        assert ev.main([*args, "--only", "H01", "H02", "U01", "--out", str(tmp_path)]) == 0
    finally:
        get_settings.cache_clear()
    assert created == [("anthropic", ""), ("openai", "")]
    out = capsys.readouterr()
    assert "fecha 2026-03-06" in out.out
    assert "3/3 con las comprobaciones automáticas OK" in out.out
    assert "Falta la clave de openai" in out.err
    [csv_path] = tmp_path.glob("fake_fake-1_*.csv")
    assert [r["id"] for r in ev.read_csv(csv_path)] == ["H01", "H02", "U01"]
