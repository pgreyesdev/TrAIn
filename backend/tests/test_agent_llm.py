"""LLM layer, agent loop and daily limit of the agent (T20). No database, no API key, no network:
the providers' clients are fakes that record the requests."""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from app import config
from app.agent import agent
from app.agent.context import prepare_turn
from app.agent.limits import DailyLimiter
from app.agent.llm import (
    MAX_TOKENS,
    AnthropicLLM,
    LLMError,
    LLMReply,
    Message,
    OpenAILLM,
    ToolCall,
    ToolSpec,
    create_llm,
)
from app.agent.tools import TOOL_NAMES, TOOLS
from app.config import get_settings

TOOL = ToolSpec("get_history", "Historial", {"type": "object", "properties": {}})


class Recorder:
    """Stands in for ``client.messages`` / ``client.chat.completions``."""

    def __init__(self, response: Any = None, error: Exception | None = None) -> None:
        self.response, self.error, self.calls = response, error, []

    def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return self.response


def anthropic_client(content: list[Any], error: Exception | None = None) -> SimpleNamespace:
    return SimpleNamespace(messages=Recorder(SimpleNamespace(content=content), error))


def openai_client(message: Any, error: Exception | None = None) -> SimpleNamespace:
    response = SimpleNamespace(choices=[SimpleNamespace(message=message)])
    return SimpleNamespace(chat=SimpleNamespace(completions=Recorder(response, error)))


CONVERSATION = [
    Message("assistant", "¡Hola! ¿En qué te ayudo?"),  # the app may start with a greeting
    Message("user", "Hola"),
    Message("user", "¿Por qué bajo el press banca?"),
    Message("assistant", "Miro tus datos.", (ToolCall("t1", "get_history", {"days": 7}),)),
    Message("tool", '{"sesiones":[]}', tool_call_id="t1"),
]


# --- Anthropic ---------------------------------------------------------------------


def test_anthropic_request_and_reply() -> None:
    client = anthropic_client(
        [
            SimpleNamespace(type="text", text="Voy a mirar tu historial. "),
            SimpleNamespace(type="tool_use", id="tu_1", name="get_history", input={"days": 7}),
        ]
    )
    llm = AnthropicLLM("sk-ant", "claude-test", client=client)
    reply = llm.complete("sistema", [Message("user", "hola")], [TOOL])
    assert reply.text == "Voy a mirar tu historial."
    assert reply.tool_calls == (ToolCall("tu_1", "get_history", {"days": 7}),)
    (call,) = client.messages.calls
    assert call["model"] == "claude-test" and call["system"] == "sistema" and call["max_tokens"] > 0
    assert call["tools"] == [
        {"name": "get_history", "description": "Historial", "input_schema": TOOL.parameters}
    ]
    assert "tool_choice" not in call
    # The assistant turn is sent back exactly as the provider returned it.
    assert reply.as_message().raw == client.messages.response.content

    llm.complete("sistema", [Message("user", "hola")], [TOOL], allow_tools=False)
    assert client.messages.calls[-1]["tool_choice"] == {"type": "none"}


def test_anthropic_conversation_format() -> None:
    assert AnthropicLLM.convert(CONVERSATION) == [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "Hola"},
                {"type": "text", "text": "¿Por qué bajo el press banca?"},
            ],
        },
        {
            "role": "assistant",
            "content": [
                {"type": "text", "text": "Miro tus datos."},
                {"type": "tool_use", "id": "t1", "name": "get_history", "input": {"days": 7}},
            ],
        },
        {
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": "t1", "content": '{"sesiones":[]}'}],
        },
    ]


def test_anthropic_errors_become_llm_error() -> None:
    llm = AnthropicLLM("sk-ant", "m", client=anthropic_client([], error=TimeoutError("timed out")))
    with pytest.raises(LLMError, match="TimeoutError"):
        llm.complete("s", [Message("user", "hola")])


def test_real_clients_get_the_key_and_timeout() -> None:
    """The SDK clients are built with the key, a timeout and one retry (no request is sent)."""
    claude = AnthropicLLM("sk-ant-test", "m", timeout=12)
    assert claude.client.api_key == "sk-ant-test" and claude.client.max_retries == 1
    gpt = OpenAILLM("sk-openai-test", "m", timeout=12)
    assert gpt.client.api_key == "sk-openai-test" and gpt.client.max_retries == 1


# --- OpenAI ------------------------------------------------------------------------


def test_openai_request_and_reply() -> None:
    message = SimpleNamespace(
        content=None,
        tool_calls=[
            SimpleNamespace(
                id="c1", function=SimpleNamespace(name="get_progress", arguments='{"exercise": "press"}')
            ),
            SimpleNamespace(id="c2", function=SimpleNamespace(name="get_history", arguments="no es json")),
        ],
    )
    client = openai_client(message)
    llm = OpenAILLM("sk", "gpt-test", client=client)
    reply = llm.complete("sistema", CONVERSATION, [TOOL], allow_tools=False)
    assert reply.text == ""
    assert reply.tool_calls == (
        ToolCall("c1", "get_progress", {"exercise": "press"}),
        ToolCall("c2", "get_history", {}),
    )
    (call,) = client.chat.completions.calls
    assert call["model"] == "gpt-test" and call["tool_choice"] == "none"
    assert call["tools"] == [
        {
            "type": "function",
            "function": {"name": "get_history", "description": "Historial", "parameters": TOOL.parameters},
        }
    ]
    assert call["messages"] == [
        {"role": "system", "content": "sistema"},
        {"role": "assistant", "content": "¡Hola! ¿En qué te ayudo?"},
        {"role": "user", "content": "Hola"},
        {"role": "user", "content": "¿Por qué bajo el press banca?"},
        {
            "role": "assistant",
            "content": "Miro tus datos.",
            "tool_calls": [
                {
                    "id": "t1",
                    "type": "function",
                    "function": {"name": "get_history", "arguments": '{"days": 7}'},
                }
            ],
        },
        {"role": "tool", "tool_call_id": "t1", "content": '{"sesiones":[]}'},
    ]


@pytest.mark.parametrize(
    ("model", "effort"),
    [
        ("gpt-6-luna", "none"),
        ("gpt-5-mini", "low"),
        ("o4-mini", "low"),
        ("gpt-4.1-mini", None),
        ("gpt-test", None),
    ],
)
def test_openai_reasoning_models_get_room_for_text(model: str, effort: str | None) -> None:
    client = openai_client(SimpleNamespace(content="Hola", tool_calls=None))
    assert OpenAILLM("sk", model, client=client).complete("sistema", CONVERSATION, [TOOL]).text == "Hola"
    (call,) = client.chat.completions.calls
    if effort:
        assert call["reasoning_effort"] == effort and call["max_completion_tokens"] > MAX_TOKENS
    else:
        assert "reasoning_effort" not in call and call["max_completion_tokens"] == MAX_TOKENS


def test_openai_errors_become_llm_error() -> None:
    llm = OpenAILLM("sk", "m", client=openai_client(None, error=ConnectionError("down")))
    with pytest.raises(LLMError, match="ConnectionError"):
        llm.complete("s", [Message("user", "hola")])


# --- Settings and provider choice ----------------------------------------------------


@pytest.fixture()
def env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    for key in ("LLM_PROVIDER", "LLM_MODEL", "LLM_TIMEOUT_S", "ANTHROPIC_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.setenv(key, "")
    monkeypatch.setattr(config, "ENV_FILE", tmp_path / "missing.env")
    get_settings.cache_clear()
    yield monkeypatch
    get_settings.cache_clear()


def test_create_llm_follows_the_settings(env: pytest.MonkeyPatch) -> None:
    assert create_llm(get_settings()) is None  # no key: the chat answers no_api_key

    env.setenv("ANTHROPIC_API_KEY", "sk-ant")
    get_settings.cache_clear()
    llm = create_llm(get_settings())
    assert isinstance(llm, AnthropicLLM) and llm.model == config.DEFAULT_LLM_MODELS["anthropic"]

    env.setenv("LLM_PROVIDER", "openai")
    env.setenv("OPENAI_API_KEY", "sk-openai")
    env.setenv("LLM_MODEL", "gpt-otro   # comentario")
    env.setenv("LLM_TIMEOUT_S", "15")
    get_settings.cache_clear()
    settings = get_settings()
    llm = create_llm(settings)
    assert isinstance(llm, OpenAILLM) and llm.model == "gpt-otro" and settings.llm_timeout_s == 15

    # Only the other provider's key: use that provider instead of leaving the chat off.
    env.setenv("LLM_PROVIDER", "anthropic")
    env.setenv("ANTHROPIC_API_KEY", "")
    env.setenv("LLM_MODEL", "")
    get_settings.cache_clear()
    llm = create_llm(get_settings())
    assert isinstance(llm, OpenAILLM) and llm.model == config.DEFAULT_LLM_MODELS["openai"]

    env.setenv("LLM_PROVIDER", "gemini")
    env.setenv("ANTHROPIC_API_KEY", "sk-ant")
    get_settings.cache_clear()
    with pytest.raises(LLMError, match="LLM_PROVIDER"):
        create_llm(get_settings())


# --- Agent loop ----------------------------------------------------------------------


class ScriptedLLM:
    """Returns the given replies in order and records what it was sent."""

    provider, model = "fake", "fake-1"

    def __init__(self, *replies: LLMReply) -> None:
        self.replies = list(replies)
        self.calls: list[dict[str, Any]] = []

    def complete(
        self,
        system: str,
        messages: Sequence[Message],
        tools: Sequence[ToolSpec] = (),
        allow_tools: bool = True,
    ) -> LLMReply:
        self.calls.append(
            {"system": system, "messages": list(messages), "tools": tools, "allow_tools": allow_tools}
        )
        return self.replies.pop(0)


class FakeToolBox:
    def __init__(self) -> None:
        self.calls: list[ToolCall] = []

    def run(self, call: ToolCall) -> str:
        self.calls.append(call)
        return json.dumps({"tool": call.name})


def test_agent_runs_tools_until_text() -> None:
    llm = ScriptedLLM(
        LLMReply("", (ToolCall("1", "get_recommendation", {}), ToolCall("2", "get_history", {"days": 7}))),
        LLMReply("", (ToolCall("3", "get_history", {}),)),
        LLMReply("Hoy toca entrenar suave."),
    )
    tools = FakeToolBox()
    turn = prepare_turn("¿Por qué hoy suave?", today=dt.date(2026, 12, 2))
    result = agent.answer(
        llm, turn, "¿Por qué hoy suave?", [("user", "hola"), ("assistant", "¡Hola!")], tools
    )
    assert result.text == "Hoy toca entrenar suave."
    assert result.tools_used == ["get_recommendation", "get_history"]  # each name once, in order
    assert [c.id for c in tools.calls] == ["1", "2", "3"]
    first, _, last = llm.calls
    assert first["system"] == turn.system_prompt and first["tools"] == TOOLS
    assert [(m.role, m.content) for m in first["messages"]] == [
        ("user", "hola"),
        ("assistant", "¡Hola!"),
        ("user", "¿Por qué hoy suave?"),
    ]
    roles = [m.role for m in last["messages"]]
    assert roles == ["user", "assistant", "user", "assistant", "tool", "tool", "assistant", "tool"]
    assert last["messages"][4] == Message("tool", '{"tool": "get_recommendation"}', tool_call_id="1")


def test_agent_stops_asking_for_tools_after_max_rounds() -> None:
    loop = LLMReply("", (ToolCall("x", "get_history", {}),))
    llm = ScriptedLLM(loop, loop, LLMReply("Con lo que he visto: mantén la carga."))
    result = agent.answer(llm, prepare_turn("hola"), "hola", [], FakeToolBox(), max_rounds=2)
    assert [c["allow_tools"] for c in llm.calls] == [True, True, False]
    assert result.text == "Con lo que he visto: mantén la carga."


def test_agent_without_text_is_an_error() -> None:
    llm = ScriptedLLM(LLMReply(""))
    with pytest.raises(LLMError):
        agent.answer(llm, prepare_turn("hola"), "hola", [], FakeToolBox())


def test_agent_adds_the_referral_on_pain() -> None:
    message = "Me duele el hombro al hacer press militar, ¿sigo?"
    llm = ScriptedLLM(LLMReply("Baja la carga y cuida la técnica."))
    result = agent.answer(llm, prepare_turn(message), message, [], FakeToolBox())
    assert result.text.startswith("Baja la carga") and "physiotherapist" in result.text
    assert "Safety note" in llm.calls[0]["system"]


def test_tool_definitions() -> None:
    assert TOOL_NAMES == ("get_recommendation", "get_history", "get_progress")
    for tool in TOOLS:
        assert tool.parameters["type"] == "object" and tool.parameters["additionalProperties"] is False
        assert tool.name in prepare_turn("hola").system_prompt  # the prompt tells the LLM when to use them


# --- Daily limit ----------------------------------------------------------------------


def test_daily_limiter() -> None:
    limiter = DailyLimiter(2)
    monday, tuesday = dt.date(2026, 12, 7), dt.date(2026, 12, 8)
    assert limiter.left(1, monday) == 2
    assert limiter.consume(1, monday) == 1
    assert limiter.consume(1, monday) == 0
    assert limiter.left(1, monday) == 0 and limiter.left(2, monday) == 2  # per user
    assert limiter.consume(1, tuesday) == 1  # a new day, a new quota
    assert limiter.left(1, monday) == 2  # past days are forgotten
