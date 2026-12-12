"""LLM layer of the agent (T20): one interface, two providers (Anthropic and OpenAI).

The agent loop (``app/agent/agent.py``) only sees :class:`LLM`: it sends the system
prompt, the conversation in a neutral format (:class:`Message`) and the tools, and
gets back text and tool calls (:class:`LLMReply`). Each provider translates that to
its own API. ``LLM_PROVIDER`` in ``backend/.env`` picks the provider and
``LLM_MODEL`` the model (default in ``app.config.DEFAULT_LLM_MODELS``).

The API key only lives in the backend (``.env``); the app never calls the provider.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from app.config import Settings

log = logging.getLogger(__name__)

MAX_TOKENS = 1024
# OpenAI reasoning models spend part of ``max_completion_tokens`` on hidden reasoning:
# with 1024 they can use it all and return no text. Give them more room and little
# reasoning (the agent's answers are short and the tools give the data). GPT-6 models
# (gpt-6-luna...) only allow function calling in Chat Completions with effort "none".
OPENAI_REASONING_MAX_TOKENS = 4096
MAX_RETRIES = 1


def _openai_reasoning_effort(model: str) -> str | None:
    """``reasoning_effort`` for the model, or ``None`` if it is not a reasoning model."""
    name = model.lower()
    if name.startswith("gpt-6"):
        return "none"
    if name.startswith("gpt-5") or (name.startswith("o") and name[1:2].isdigit()):
        return "low"
    return None


class LLMError(Exception):
    """The provider failed, timed out or answered something unusable."""


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]  # JSON Schema of the arguments


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class Message:
    """One item of the conversation, the same for every provider.

    - ``user``: ``content``.
    - ``assistant``: ``content`` and the ``tool_calls`` it asked for. ``raw`` keeps the
      provider's own message so it can be sent back unchanged.
    - ``tool``: the result (``content``, JSON) of the call ``tool_call_id``.
    """

    role: Literal["user", "assistant", "tool"]
    content: str = ""
    tool_calls: tuple[ToolCall, ...] = ()
    tool_call_id: str | None = None
    raw: Any = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class LLMReply:
    text: str
    tool_calls: tuple[ToolCall, ...] = ()
    raw: Any = field(default=None, compare=False, repr=False)

    def as_message(self) -> Message:
        return Message("assistant", self.text, self.tool_calls, raw=self.raw)


class LLM(Protocol):
    provider: str
    model: str

    def complete(
        self,
        system: str,
        messages: Sequence[Message],
        tools: Sequence[ToolSpec] = (),
        allow_tools: bool = True,
    ) -> LLMReply:
        """One call to the model. ``allow_tools=False`` forces a text answer."""
        ...


# ---------------------------------------------------------------------------
# Anthropic (Claude)
# ---------------------------------------------------------------------------


class AnthropicLLM:
    provider = "anthropic"

    def __init__(self, api_key: str, model: str, timeout: float = 30.0, client: Any = None) -> None:
        if client is None:
            import anthropic

            client = anthropic.Anthropic(api_key=api_key, timeout=timeout, max_retries=MAX_RETRIES)
        self.client = client
        self.model = model

    def complete(
        self,
        system: str,
        messages: Sequence[Message],
        tools: Sequence[ToolSpec] = (),
        allow_tools: bool = True,
    ) -> LLMReply:
        kwargs: dict[str, Any] = {
            "model": self.model,
            "max_tokens": MAX_TOKENS,
            "system": system,
            "messages": self.convert(messages),
        }
        if tools:
            kwargs["tools"] = [
                {"name": t.name, "description": t.description, "input_schema": t.parameters} for t in tools
            ]
            if not allow_tools:
                kwargs["tool_choice"] = {"type": "none"}
        try:
            response = self.client.messages.create(**kwargs)
        except Exception as exc:  # anthropic.APIError, timeouts, bad responses
            raise LLMError(f"Anthropic: {type(exc).__name__}: {exc}") from exc
        text = "".join(getattr(b, "text", "") for b in response.content if b.type == "text")
        calls = tuple(
            ToolCall(b.id, b.name, dict(b.input or {})) for b in response.content if b.type == "tool_use"
        )
        return LLMReply(text.strip(), calls, raw=list(response.content))

    @staticmethod
    def convert(messages: Sequence[Message]) -> list[dict[str, Any]]:
        """Neutral messages -> Anthropic ``messages`` (tool results go in a user turn;
        consecutive turns of the same role are merged)."""
        out: list[dict[str, Any]] = []
        for m in messages:
            if m.role == "tool":
                role = "user"
                blocks: list[Any] = [
                    {"type": "tool_result", "tool_use_id": m.tool_call_id, "content": m.content}
                ]
            elif m.role == "assistant":
                role = "assistant"
                if m.raw is not None:
                    blocks = list(m.raw)
                else:
                    blocks = [{"type": "text", "text": m.content}] if m.content else []
                    blocks += [
                        {"type": "tool_use", "id": c.id, "name": c.name, "input": c.arguments}
                        for c in m.tool_calls
                    ]
            else:
                role = "user"
                blocks = [{"type": "text", "text": m.content}]
            if not blocks:
                continue
            if out and out[-1]["role"] == role:
                out[-1]["content"].extend(blocks)
            else:
                out.append({"role": role, "content": blocks})
        while out and out[0]["role"] != "user":  # the conversation must start with the user
            out.pop(0)
        return out


# ---------------------------------------------------------------------------
# OpenAI
# ---------------------------------------------------------------------------


class OpenAILLM:
    provider = "openai"

    def __init__(self, api_key: str, model: str, timeout: float = 30.0, client: Any = None) -> None:
        if client is None:
            import openai

            client = openai.OpenAI(api_key=api_key, timeout=timeout, max_retries=MAX_RETRIES)
        self.client = client
        self.model = model

    def complete(
        self,
        system: str,
        messages: Sequence[Message],
        tools: Sequence[ToolSpec] = (),
        allow_tools: bool = True,
    ) -> LLMReply:
        kwargs: dict[str, Any] = {
            "model": self.model,
            "max_completion_tokens": MAX_TOKENS,
            "messages": [{"role": "system", "content": system}, *self.convert(messages)],
        }
        effort = _openai_reasoning_effort(self.model)
        if effort is not None:
            kwargs["max_completion_tokens"] = OPENAI_REASONING_MAX_TOKENS
            kwargs["reasoning_effort"] = effort
        if tools:
            kwargs["tools"] = [
                {
                    "type": "function",
                    "function": {"name": t.name, "description": t.description, "parameters": t.parameters},
                }
                for t in tools
            ]
            if not allow_tools:
                kwargs["tool_choice"] = "none"
        try:
            response = self.client.chat.completions.create(**kwargs)
            choice = response.choices[0]
            message = choice.message
        except Exception as exc:  # openai.APIError, timeouts, empty choices
            raise LLMError(f"OpenAI: {type(exc).__name__}: {exc}") from exc
        if not message.content and not message.tool_calls:
            log.warning("OpenAI returned no text (finish_reason=%s)", getattr(choice, "finish_reason", None))
        calls = tuple(
            ToolCall(c.id, c.function.name, _json_arguments(c.function.arguments))
            for c in (message.tool_calls or [])
        )
        return LLMReply((message.content or "").strip(), calls)

    @staticmethod
    def convert(messages: Sequence[Message]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for m in messages:
            if m.role == "tool":
                out.append({"role": "tool", "tool_call_id": m.tool_call_id, "content": m.content})
            elif m.role == "assistant" and m.tool_calls:
                out.append(
                    {
                        "role": "assistant",
                        "content": m.content or None,
                        "tool_calls": [
                            {
                                "id": c.id,
                                "type": "function",
                                "function": {"name": c.name, "arguments": json.dumps(c.arguments)},
                            }
                            for c in m.tool_calls
                        ],
                    }
                )
            else:
                out.append({"role": m.role, "content": m.content})
        return out


def _json_arguments(raw: str | None) -> dict[str, Any]:
    try:
        value = json.loads(raw or "{}")
    except json.JSONDecodeError:
        log.warning("Tool arguments are not JSON: %r", raw)
        return {}
    return value if isinstance(value, dict) else {}


PROVIDERS: dict[str, type[AnthropicLLM] | type[OpenAILLM]] = {
    "anthropic": AnthropicLLM,
    "openai": OpenAILLM,
}


def create_llm(settings: Settings) -> LLM | None:
    """The LLM chosen in the settings, or ``None`` if its API key is missing."""
    if not settings.llm_configured:
        log.warning("Chat off: no API key for LLM_PROVIDER=%s", settings.llm_provider)
        return None
    cls = PROVIDERS.get(settings.llm_provider)
    if cls is None:
        raise LLMError(f"LLM_PROVIDER desconocido: {settings.llm_provider!r} (anthropic | openai)")
    log.info("Chat LLM: %s, model %s", settings.llm_provider, settings.llm_model_name)
    return cls(settings.llm_api_key, settings.llm_model_name, settings.llm_timeout_s)
