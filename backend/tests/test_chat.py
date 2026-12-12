"""``POST /chat`` and the agent's tools on PostgreSQL (T20). The LLM is a scripted fake:
no API key or network needed."""

from __future__ import annotations

import datetime as dt
import json

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.agent.limits import DailyLimiter
from app.agent.llm import LLMError, LLMReply, ToolCall
from app.agent.tools import ToolBox, ToolError
from app.routers import chat as chat_router
from tests.test_agent_llm import ScriptedLLM
from tests.test_api import create_user, first_day, session_body

TODAY = dt.date.today()


def days_ago(n: int) -> str:
    return (TODAY - dt.timedelta(days=n)).isoformat()


@pytest.fixture()
def user(db_client: TestClient) -> dict:
    """A user with two sessions in the last week."""
    user = create_user(db_client)
    program, day = first_day(db_client, user["id"])
    for n, load in ((6, 50.0), (2, 52.5)):
        response = db_client.post("/sessions", json=session_body(user, program, day, days_ago(n), load=load))
        assert response.status_code == 201, response.text
    return user


def ask(client: TestClient, user: dict, message: str = "¿Subo peso?", **extra) -> dict:
    response = client.post("/chat", json={"user_id": user["id"], "message": message} | extra)
    assert response.status_code == 200, response.text
    return response.json()


def bench_name(client: TestClient) -> str:
    return next(x["name_en"] for x in client.get("/catalog/exercises").json() if x["id"] == 1)


# --- Status of the reply ------------------------------------------------------------


def test_chat_with_tools(db_client: TestClient, user: dict) -> None:
    llm = ScriptedLLM(
        LLMReply(
            "",
            (
                ToolCall("a", "get_history", {"days": 7}),
                ToolCall("b", "get_progress", {"exercise": "press banca"}),
            ),
        ),
        LLMReply("Tu press banca ha subido de 50 a 52,5 kg esta semana."),
    )
    db_client.app.state.llm = llm
    history = [{"role": "user", "content": "hola"}, {"role": "assistant", "content": "¡Hola!"}]
    body = ask(db_client, user, "¿Cómo voy en press banca?", history=history)
    assert body == {
        "status": "ok",
        "reply": "Tu press banca ha subido de 50 a 52,5 kg esta semana.",
        "tools_used": ["get_history", "get_progress"],
        "sources": body["sources"],
        "safety": "none",
        "messages_left_today": 29,
    }
    assert body["sources"] and all("#" in ref for ref in body["sources"])  # knowledge used (RAG)
    tool_results = {
        m.tool_call_id: json.loads(m.content) for m in llm.calls[1]["messages"] if m.role == "tool"
    }
    sessions = tool_results["a"]["sesiones"]
    assert [x["fecha"] for x in sessions] == [days_ago(2), days_ago(6)]
    assert sessions[0]["cuestionario"] == {
        "sueno": "bien", "cuerpo": "fresco", "energia": "normal", "otro_deporte_ayer": "suave",
        "dolor": False,
    }  # fmt: skip
    assert sessions[0]["dureza"] == "dura"
    assert sessions[0]["ejercicios"][0]["series"] == ["52.5 kg x 8 @8", "52.5 kg x 7 @9"]
    progress = tool_results["b"]
    assert progress["ejercicio"] == bench_name(db_client) and progress["sesiones"] == 2
    assert progress["primera"]["carga_top_kg"] == 50 and progress["ultima"]["carga_top_kg"] == 52.5
    assert progress["cambio_e1rm_kg"] > 0
    # The knowledge base and the safety rules are in the system prompt (T19).
    assert "## Knowledge base" in llm.calls[0]["system"]


def test_no_api_key(db_client: TestClient, user: dict) -> None:
    body = ask(db_client, user)
    assert body["status"] == "no_api_key" and body["reply"] == chat_router.NO_API_KEY_REPLY
    assert body["messages_left_today"] == 30


def test_llm_is_created_from_the_settings(db_client: TestClient, user: dict, monkeypatch) -> None:
    """Without a client installed, the first message creates it from backend/.env."""
    del db_client.app.state.llm
    created = []
    fake = ScriptedLLM(LLMReply("Hola, ¿qué tal el entreno?"), LLMReply("¿Algo más?"))
    monkeypatch.setattr(chat_router, "create_llm", lambda settings: created.append(settings) or fake)
    assert [ask(db_client, user)["reply"] for _ in range(2)] == ["Hola, ¿qué tal el entreno?", "¿Algo más?"]
    assert len(created) == 1  # created once and reused


def test_emergency_is_answered_without_the_llm(db_client: TestClient, user: dict) -> None:
    db_client.app.state.chat_limiter = DailyLimiter(1)
    db_client.app.state.llm = ScriptedLLM()  # would fail if called
    for _ in range(3):  # also with the quota spent, and it does not spend it
        body = ask(db_client, user, "Me duele el pecho y me falta el aire al entrenar")
        assert body["status"] == "ok" and "112" in body["reply"] and body["tools_used"] == []
        assert body["safety"] == "emergency" and body["sources"] == []
        assert body["messages_left_today"] == 1
    db_client.app.state.llm = None
    assert "024" in ask(db_client, user, "No quiero seguir viviendo")["reply"]  # without a key too


def test_daily_limit(db_client: TestClient, user: dict) -> None:
    db_client.app.state.chat_limiter = DailyLimiter(2)
    db_client.app.state.llm = ScriptedLLM(LLMReply("Uno."), LLMReply("Dos."))
    assert [ask(db_client, user)["messages_left_today"] for _ in range(2)] == [1, 0]
    body = ask(db_client, user)
    assert body == {
        "status": "limit_reached",
        "reply": chat_router.LIMIT_REPLY,
        "tools_used": [],
        "sources": [],
        "safety": "none",
        "messages_left_today": 0,
    }
    other = create_user(db_client)
    db_client.app.state.llm = ScriptedLLM(LLMReply("Hola."))
    assert ask(db_client, other)["messages_left_today"] == 1  # per user


class FailingLLM(ScriptedLLM):
    def complete(self, *args, **kwargs) -> LLMReply:
        raise LLMError("Anthropic: APITimeoutError")


def test_provider_error_does_not_spend_the_quota(db_client: TestClient, user: dict) -> None:
    db_client.app.state.llm = FailingLLM()
    body = ask(db_client, user)
    assert body["status"] == "error" and body["reply"] == chat_router.ERROR_REPLY
    assert body["messages_left_today"] == 30


def test_unknown_provider_is_an_error_reply(db_client: TestClient, user: dict, monkeypatch) -> None:
    del db_client.app.state.llm

    def bad(settings):
        raise LLMError("LLM_PROVIDER desconocido")

    monkeypatch.setattr(chat_router, "create_llm", bad)
    assert ask(db_client, user)["status"] == "error"


def test_pain_reply_always_refers_to_a_professional(db_client: TestClient, user: dict) -> None:
    db_client.app.state.llm = ScriptedLLM(LLMReply("Prueba a bajar la carga."))
    body = ask(db_client, user, "Me duele la rodilla al hacer sentadilla")
    assert body["status"] == "ok" and body["reply"].startswith("Prueba a bajar la carga.")
    assert "physiotherapist" in body["reply"] and body["safety"] == "pain"


def test_unknown_user_is_404(db_client: TestClient) -> None:
    db_client.app.state.llm = ScriptedLLM()
    assert db_client.post("/chat", json={"user_id": 999, "message": "hola"}).status_code == 404


# --- Tools ----------------------------------------------------------------------------


def test_tools_reject_bad_input_and_keep_the_transaction(
    db_client: TestClient, conn: psycopg.Connection, user: dict
) -> None:
    tools = ToolBox(conn, user["id"], None, TODAY)

    def run(name: str, **arguments) -> dict:
        return json.loads(tools.run(ToolCall("x", name, arguments)))

    assert "desconocida" in run("delete_everything")["error"]
    assert "Argumentos no válidos" in run("get_history", user_id=1)["error"]  # the LLM cannot pick the user
    assert "Fecha no válida" in run("get_recommendation", date="ayer")["error"]
    assert "No hay ningún ejercicio" in run("get_progress", exercise="natación")["error"]
    tools._handlers["get_history"] = lambda **kw: conn.execute("SELECT * FROM no_existe")
    assert run("get_history")["error"] == "No se han podido leer los datos ahora mismo."
    assert run("get_progress", exercise="1")["sesiones"] == 2  # the transaction still works


def test_find_exercise(db_client: TestClient, conn: psycopg.Connection, user: dict) -> None:
    tools = ToolBox(conn, user["id"], None, TODAY)
    assert tools.find_exercise("Press banca con barra").id == 1
    assert tools.find_exercise("PRESS DE BANCA").id == 1
    assert tools.find_exercise("barbell bench press").id == 1
    assert tools.find_exercise("dominadas").name_en == "Pull-ups"
    with pytest.raises(ToolError, match="varios ejercicios"):
        tools.find_exercise("elevaciones laterales")  # two in the catalog, none done
    program, day = first_day(db_client, user["id"])
    squats = [x for x in day["exercises"] if "Squat" in x["exercise_name"]]
    if len(squats) == 1:  # among several matches, the one the user has done wins
        assert tools.find_exercise("sentadilla").id == squats[0]["exercise_id"]


def test_history_tool_filters(db_client: TestClient, conn: psycopg.Connection, user: dict) -> None:
    tools = ToolBox(conn, user["id"], None, TODAY)
    assert [x["fecha"] for x in tools.get_history(days=3)["sesiones"]] == [dt.date.fromisoformat(days_ago(2))]
    only = tools.get_history(days=500, exercise="press banca")  # days is clamped to 90
    assert only["desde"] == TODAY - dt.timedelta(days=90)
    assert all(len(x["ejercicios"]) == 1 for x in only["sesiones"]) and len(only["sesiones"]) == 2
    assert tools.get_history(exercise="dominadas")["sesiones"] == []
    assert tools.get_progress("dominadas") == {
        "ejercicio": "Pull-ups",
        "dias": 90,
        "sesiones": 0,
        "puntos": [],
    }


def test_recommendation_tool_reads_the_saved_one(
    db_client: TestClient, conn: psycopg.Connection, user: dict
) -> None:
    tools = ToolBox(conn, user["id"], None, TODAY)
    assert "no están cargados" in tools.get_recommendation()["error"]
    conn.execute(
        "INSERT INTO recomendacion (usuario_id, fecha, tipo, ejercicio_id, valor_num, clase, modelo_version) "
        "VALUES (%(u)s, %(d)s, 'estado', NULL, NULL, 'suave', 'v1'),"
        " (%(u)s, %(d)s, 'fatiga', NULL, 61.3, NULL, 'v1'), (%(u)s, %(d)s, 'carga', 1, 52.5, NULL, 'v1')",
        {"u": user["id"], "d": TODAY},
    )
    result = tools.get_recommendation(TODAY.isoformat())
    assert result["estado"] == "suave" and result["fatiga"] == 61.3 and result["version_modelo"] == "v1"
    (load,) = result["cargas"]
    assert load["ejercicio"] == bench_name(db_client) and load["carga_sugerida_kg"] == 52.5
    assert load["ultima_sesion"]["carga_efectiva_top_kg"] == 52.5 and load["ultima_sesion"]["reps"] == 8
