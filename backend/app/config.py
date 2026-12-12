"""Settings read from the environment and from ``backend/.env`` (never committed)."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
DEFAULT_DATABASE_URL = "postgresql://train:train@localhost:5432/train"
DEFAULT_MODELS_DIR = Path(__file__).resolve().parents[2] / "ml" / "artifacts"
# Model of each provider when LLM_MODEL is empty (T20). Change it in backend/.env.
DEFAULT_LLM_MODELS = {"anthropic": "claude-haiku-5-5", "openai": "gpt-6-luna"}
LLM_KEY_VARS = {"anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY"}

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Settings:
    database_url: str
    llm_provider: str
    anthropic_api_key: str
    openai_api_key: str
    max_messages_per_day: int
    models_dir: Path
    llm_model: str = ""
    llm_timeout_s: float = 30.0
    # OAuth client ids accepted as the audience of Google ID tokens (T25). The first one is
    # the web client id the app passes to Google; empty: Google sign-in is off.
    google_client_ids: tuple[str, ...] = ()

    @property
    def llm_configured(self) -> bool:
        return bool(self.llm_api_key)

    @property
    def llm_api_key(self) -> str:
        return self.openai_api_key if self.llm_provider == "openai" else self.anthropic_api_key

    @property
    def llm_model_name(self) -> str:
        return self.llm_model or DEFAULT_LLM_MODELS.get(self.llm_provider, "")


def _clean(value: str | None) -> str:
    """Values from .env may carry an inline comment (``anthropic   # anthropic | openai``)."""
    return (value or "").split("#", 1)[0].strip()


def _llm_provider() -> str:
    """``LLM_PROVIDER`` (default ``anthropic``). If that provider has no API key but the
    other one has, use the other one: a deployment with only ``OPENAI_API_KEY`` must not
    leave the chat off because ``LLM_PROVIDER`` kept its default."""
    provider = _clean(os.getenv("LLM_PROVIDER")).lower() or "anthropic"
    if provider in LLM_KEY_VARS and not _clean(os.getenv(LLM_KEY_VARS[provider])):
        others = [p for p, var in LLM_KEY_VARS.items() if p != provider and _clean(os.getenv(var))]
        if others:
            log.warning(
                "LLM_PROVIDER=%s but %s is empty: using %s (%s is set)",
                provider,
                LLM_KEY_VARS[provider],
                others[0],
                LLM_KEY_VARS[others[0]],
            )
            return others[0]
    return provider


@lru_cache
def get_settings() -> Settings:
    # Variables already set in the environment win over backend/.env.
    load_dotenv(ENV_FILE, override=False)
    return Settings(
        database_url=_clean(os.getenv("DATABASE_URL")) or DEFAULT_DATABASE_URL,
        llm_provider=_llm_provider(),
        anthropic_api_key=_clean(os.getenv("ANTHROPIC_API_KEY")),
        openai_api_key=_clean(os.getenv("OPENAI_API_KEY")),
        max_messages_per_day=int(_clean(os.getenv("MAX_MESSAGES_PER_DAY")) or 30),
        models_dir=Path(_clean(os.getenv("MODELS_DIR")) or DEFAULT_MODELS_DIR),
        llm_model=_clean(os.getenv("LLM_MODEL")),
        llm_timeout_s=float(_clean(os.getenv("LLM_TIMEOUT_S")) or 30),
        google_client_ids=tuple(
            c.strip() for c in _clean(os.getenv("GOOGLE_CLIENT_ID")).split(",") if c.strip()
        ),
    )
