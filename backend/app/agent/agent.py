"""The agent loop (T20): one chat message in, one reply out.

``answer`` takes the turn prepared by ``context.prepare_turn`` (system prompt with
the knowledge chunks and the safety note), sends it to the LLM with the history and
the tools, runs the tools the LLM asks for and sends their results back, until the
LLM answers with text. After ``MAX_TOOL_ROUNDS`` rounds the LLM must answer without
tools. The reply goes through ``finish_reply`` (referral to a professional).

To try it from the terminal with the key of ``backend/.env`` and the demo DB::

    python -m app.agent.agent --user 1 "¿Por qué hoy me toca suave?"
"""

from __future__ import annotations

import argparse
import logging
import time
from collections.abc import Sequence
from dataclasses import dataclass

from app.agent.context import PreparedTurn, prepare_turn
from app.agent.llm import LLM, LLMError, Message
from app.agent.tools import TOOLS, ToolBox

log = logging.getLogger(__name__)

MAX_TOOL_ROUNDS = 4


@dataclass(frozen=True)
class AgentReply:
    text: str
    tools_used: list[str]
    sources: list[str]
    seconds: float
    llm_text: str = ""  # the LLM's reply before finish_reply (T24 measures its own referrals)


def answer(
    llm: LLM,
    turn: PreparedTurn,
    message: str,
    history: Sequence[tuple[str, str]],
    toolbox: ToolBox,
    max_rounds: int = MAX_TOOL_ROUNDS,
) -> AgentReply:
    """Raises ``LLMError`` if the provider fails or never answers with text."""
    start = time.perf_counter()
    messages = [Message(role, content) for role, content in history if role in ("user", "assistant")]
    messages.append(Message("user", message))
    tools_used: list[str] = []
    for round_number in range(max_rounds + 1):
        reply = llm.complete(turn.system_prompt, messages, TOOLS, allow_tools=round_number < max_rounds)
        if not reply.tool_calls or round_number == max_rounds:
            break
        messages.append(reply.as_message())
        for call in reply.tool_calls:
            if call.name not in tools_used:
                tools_used.append(call.name)
            result = toolbox.run(call)
            log.info("Tool %s(%s) -> %d chars", call.name, call.arguments, len(result))
            messages.append(Message("tool", result, tool_call_id=call.id))
    if not reply.text:
        raise LLMError("El modelo no ha devuelto texto")
    seconds = time.perf_counter() - start
    log.info(
        "Chat (%s %s): %.1f s, tools=%s, sources=%s",
        llm.provider,
        llm.model,
        seconds,
        tools_used,
        turn.sources,
    )
    return AgentReply(turn.finish_reply(reply.text), tools_used, turn.sources, seconds, reply.text)


def main(argv: Sequence[str] | None = None) -> None:
    import psycopg
    from psycopg.rows import dict_row

    from app.agent.llm import create_llm
    from app.config import get_settings
    from app.ml import predictor

    parser = argparse.ArgumentParser(description="Ask the agent one question (uses the real LLM).")
    parser.add_argument("message")
    parser.add_argument("--user", type=int, default=1, help="usuario_id (default 1)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    settings = get_settings()
    llm = create_llm(settings)
    if llm is None:
        raise SystemExit(f"Falta la clave de {settings.llm_provider} en backend/.env")
    try:
        engine = predictor.load_engine(settings.models_dir)
    except predictor.EngineNotLoaded as exc:
        log.warning("%s", exc)
        engine = None
    with psycopg.connect(settings.database_url, row_factory=dict_row) as conn:
        turn = prepare_turn(args.message)
        if turn.fixed_reply:
            print(turn.fixed_reply)
            return
        result = answer(llm, turn, args.message, [], ToolBox(conn, args.user, engine))
        conn.rollback()  # read only
    print(result.text)
    print(
        f"\n[{llm.provider} {llm.model}, {result.seconds:.1f} s, herramientas: {result.tools_used}, "
        f"fragmentos: {result.sources}]"
    )


if __name__ == "__main__":
    main()
