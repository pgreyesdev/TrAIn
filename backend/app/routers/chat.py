"""``POST /chat`` (T20): the conversational agent.

Order of the checks (``docs/api.md`` §3.9; ``status`` is never an HTTP error):

1. Unknown user: 404.
2. Emergency or self-harm (``safety.check_message``): fixed reply with ``ok``, without
   the LLM and without spending the daily quota.
3. No API key for ``LLM_PROVIDER``: ``no_api_key``.
4. ``MAX_MESSAGES_PER_DAY`` reached: ``limit_reached``.
5. The agent (LLM + tools + knowledge base): ``ok``; ``error`` if the provider fails
   or times out (the message does not count).
"""

from __future__ import annotations

import datetime as dt
import logging
from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, Request

from app import auth, repo
from app import schemas as s
from app.agent import agent
from app.agent.context import prepare_turn
from app.agent.limits import DailyLimiter
from app.agent.llm import LLM, LLMError, create_llm
from app.agent.tools import ToolBox
from app.config import get_settings
from app.db import get_conn

log = logging.getLogger(__name__)

router = APIRouter(tags=["chat"])
Conn = Annotated[psycopg.Connection, Depends(get_conn)]
NOT_FOUND = {404: {"model": s.ErrorResponse, "description": "Not found"}}

NO_API_KEY_REPLY = (
    "The chat is not available: the assistant's key is not configured on the server. "
    "Meanwhile, the Today screen has your recommendation with its explanation."
)
LIMIT_REPLY = "You have reached today's message limit. Come back tomorrow and we'll carry on."
ERROR_REPLY = (
    "I can't answer right now: the assistant is not available or took too long. Please try again in a moment."
)


def get_limiter(request: Request) -> DailyLimiter:
    limiter = getattr(request.app.state, "chat_limiter", None)
    if limiter is None:
        limiter = request.app.state.chat_limiter = DailyLimiter(get_settings().max_messages_per_day)
    return limiter


def get_llm(request: Request) -> LLM | None:
    """The LLM client, created on first use from the settings (``None`` without an API
    key). Tests install their own (or ``None``) in ``app.state.llm``."""
    if not hasattr(request.app.state, "llm"):
        request.app.state.llm = create_llm(get_settings())
    return request.app.state.llm


@router.post("/chat", response_model=s.ChatResponse, responses=NOT_FOUND)
def chat(data: s.ChatRequest, conn: Conn, request: Request) -> s.ChatResponse:
    repo.require_user(conn, data.user_id)
    auth.authorize(request, conn, data.user_id)
    limiter = get_limiter(request)
    today = dt.date.today()
    history = [(m.role, m.content) for m in data.history]
    turn = prepare_turn(data.message, history, today)

    def response(
        status: s.ChatStatus,
        reply: str,
        tools: list[str] | None = None,
        left: int | None = None,
        sources: list[str] | None = None,
    ):
        left = limiter.left(data.user_id, today) if left is None else left
        return s.ChatResponse(
            status=status,
            reply=reply,
            tools_used=tools or [],
            sources=sources or [],
            safety=str(turn.safety.category),
            messages_left_today=left,
        )

    if turn.fixed_reply:
        log.info("Chat: fixed safety reply (%s)", turn.safety.category)
        return response(s.ChatStatus.ok, turn.fixed_reply)
    try:
        llm = get_llm(request)
    except LLMError as exc:  # unknown LLM_PROVIDER
        log.error("%s", exc)
        return response(s.ChatStatus.error, ERROR_REPLY)
    if llm is None:
        return response(s.ChatStatus.no_api_key, NO_API_KEY_REPLY)
    if limiter.left(data.user_id, today) <= 0:
        return response(s.ChatStatus.limit_reached, LIMIT_REPLY, left=0)

    toolbox = ToolBox(conn, data.user_id, getattr(request.app.state, "engine", None), today)
    try:
        result = agent.answer(llm, turn, data.message, history, toolbox)
    except LLMError as exc:
        log.warning("Chat failed: %s", exc)
        return response(s.ChatStatus.error, ERROR_REPLY)
    left = limiter.consume(data.user_id, today)
    return response(s.ChatStatus.ok, result.text, result.tools_used, left, result.sources)
