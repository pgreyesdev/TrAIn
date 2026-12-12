"""Settings and start-up of the real backend (T15). No database needed."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config
from app import schemas as s
from app.config import get_settings
from app.db import create_pool
from app.main import create_app
from app.ml import predictor

ENV_KEYS = ("DATABASE_URL", "LLM_PROVIDER", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "MAX_MESSAGES_PER_DAY",
            "MODELS_DIR", "LLM_MODEL", "LLM_TIMEOUT_S")  # fmt: skip
UNREACHABLE_DB = "postgresql://nobody:x@127.0.0.1:1/none_test"


@pytest.fixture()
def env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[pytest.MonkeyPatch]:
    """A clean environment, no backend/.env and fresh settings."""
    for key in ENV_KEYS:
        monkeypatch.setenv(key, "")  # so that undo also removes what load_dotenv adds
        monkeypatch.delenv(key)
    monkeypatch.setattr(config, "ENV_FILE", tmp_path / "missing.env")
    get_settings.cache_clear()
    yield monkeypatch
    get_settings.cache_clear()


def test_defaults(env: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    assert settings.database_url == config.DEFAULT_DATABASE_URL
    assert settings.llm_provider == "anthropic" and settings.llm_configured is False
    assert settings.max_messages_per_day == 30
    assert settings.models_dir == config.DEFAULT_MODELS_DIR


def test_env_file_with_inline_comments_and_environment_wins(env: pytest.MonkeyPatch, tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "LLM_PROVIDER=OpenAI   # anthropic | openai\n"
        "OPENAI_API_KEY=sk-test\n"
        "MAX_MESSAGES_PER_DAY=5 # por usuario\n"
        "DATABASE_URL=postgresql://from-file/train\n",
        encoding="utf-8",
    )
    env.setattr(config, "ENV_FILE", env_file)
    env.setenv("DATABASE_URL", "postgresql://from-env/train")
    settings = get_settings()
    assert settings.llm_provider == "openai" and settings.llm_configured is True
    assert settings.max_messages_per_day == 5
    assert settings.database_url == "postgresql://from-env/train"


@pytest.mark.parametrize(
    ("provider", "anthropic_key", "openai_key", "used", "configured"),
    [
        ("anthropic", "sk-ant", "", "anthropic", True),
        ("anthropic", "", "sk-openai", "openai", True),  # only the other key: use that provider
        ("openai", "", "sk-openai", "openai", True),
        ("openai", "sk-ant", "", "anthropic", True),
        ("openai", "sk-ant", "sk-openai", "openai", True),
        ("anthropic", "", "", "anthropic", False),
    ],
)
def test_llm_configured_follows_the_provider(
    env: pytest.MonkeyPatch, provider: str, anthropic_key: str, openai_key: str, used: str, configured: bool
) -> None:
    env.setenv("LLM_PROVIDER", provider)
    env.setenv("ANTHROPIC_API_KEY", anthropic_key)
    env.setenv("OPENAI_API_KEY", openai_key)
    settings = get_settings()
    assert settings.llm_provider == used and settings.llm_configured is configured


def test_starts_without_database_or_models(env: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The API starts with nothing: /health reports it and the rest answers 503, not 500."""
    env.setenv("DATABASE_URL", UNREACHABLE_DB)
    env.setenv("MODELS_DIR", str(tmp_path / "no-models"))
    env.setenv("ANTHROPIC_API_KEY", "sk-ant")
    app = create_app()  # lifespan creates its own pool and tries to load the engine
    with TestClient(app) as client:
        assert app.state.engine is None
        assert client.get("/health").json() == {
            "status": "ok",
            "api_version": s.API_VERSION,
            "database": False,
            "models_loaded": False,
            "model_version": None,
            "llm_configured": True,
        }
        response = client.get("/users/1/recommendations")
        assert response.status_code == 503 and response.json() == {"detail": "Database not available"}
    assert not hasattr(app.state, "pool")  # the pool the app opened is closed on shutdown


def test_engine_not_loaded_messages(tmp_path: Path) -> None:
    with pytest.raises(predictor.EngineNotLoaded, match="Faltan artefactos"):
        predictor.load_engine(tmp_path)
    for name in predictor.ARTIFACTS.values():
        (tmp_path / name).write_bytes(b"not a joblib file")
    with pytest.raises(predictor.EngineNotLoaded, match="No se pudieron cargar"):
        predictor.load_engine(tmp_path)


def test_unhandled_errors_are_500_with_an_english_detail() -> None:
    app = create_app()

    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError("bug")

    app.state.pool = create_pool(UNREACHABLE_DB)
    app.state.engine = None
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/boom")
    app.state.pool.close()
    assert response.status_code == 500 and response.json() == {"detail": "Internal error"}


@pytest.mark.parametrize(
    ("value", "expected"),
    [(None, None), (float("nan"), None), ("abc", None), ("2.5", 2.5), (3, 3.0)],
)
def test_as_float(value, expected) -> None:
    assert predictor.as_float(value) == expected
