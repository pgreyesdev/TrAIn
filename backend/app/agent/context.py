"""Everything the agent needs for one chat message, before calling the LLM (T19).

``prepare_turn`` runs the safety check and the retrieval and builds the system
prompt. ``POST /chat`` (T20) will:

1. call ``prepare_turn(message, history)``;
2. if ``fixed_reply`` is set (emergency or self-harm), answer with it without
   calling the LLM;
3. otherwise send ``system_prompt``, the history and the message to the LLM with
   the tools;
4. pass the LLM's reply through ``finish_reply`` (adds the referral to a
   professional when the message needed it).
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass

from app.agent.prompts import build_system_prompt
from app.agent.rag import TOP_K, Hit, KnowledgeBase, get_knowledge_base, retrieval_query
from app.agent.safety import SafetyCheck, check_message, ensure_referral


@dataclass(frozen=True)
class PreparedTurn:
    system_prompt: str
    safety: SafetyCheck
    hits: tuple[Hit, ...]
    fixed_reply: str | None

    @property
    def sources(self) -> list[str]:
        """Knowledge chunks used (for logs and the T24 evaluation)."""
        return [h.chunk.ref for h in self.hits]

    def finish_reply(self, reply: str) -> str:
        return ensure_referral(reply, self.safety)


def prepare_turn(
    message: str,
    history: Sequence[tuple[str, str]] = (),
    today: dt.date | None = None,
    kb: KnowledgeBase | None = None,
    k: int = TOP_K,
) -> PreparedTurn:
    """``history``: previous ``(role, content)`` turns, oldest first, as in ``ChatRequest``."""
    safety = check_message(message)
    if safety.fixed_reply:
        return PreparedTurn("", safety, (), safety.fixed_reply)
    hits = tuple((kb or get_knowledge_base()).search(retrieval_query(message, history), k=k))
    return PreparedTurn(build_system_prompt(hits, safety, today), safety, hits, None)
