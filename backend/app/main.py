"""TrAIn backend (T13-T14, T20): FastAPI over PostgreSQL with the T03 contract, the AI engine and the agent.

Run from ``backend/`` (with the DB of ``docker-compose.yml`` up)::

    uvicorn app.main:app --reload --port 8000

Same routes and models as ``app/mock.py``; the models come from ``app/schemas.py``.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request, status
from fastapi.responses import JSONResponse

from app import auth
from app import schemas as s
from app.config import get_settings
from app.db import create_pool
from app.ml import predictor
from app.mock import TAGS
from app.routers import auth as auth_router
from app.routers import catalog, chat, nutrition, progress, recommendations, sessions, system, users

log = logging.getLogger("app")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    if not hasattr(app.state, "engine"):  # tests may install their own engine (or None)
        app.state.engine = _load_engine()
    pool = getattr(app.state, "pool", None)
    owns_pool = pool is None
    if owns_pool:  # tests may install their own pool
        pool = create_pool(get_settings().database_url)
        pool.open(wait=False)
        app.state.pool = pool
        auth.ensure_schema_on_start(pool)  # cuenta and token_sesion (T25)
    try:
        yield
    finally:
        if owns_pool:
            pool.close()
            del app.state.pool


def _load_engine() -> predictor.Engine | None:
    """The API starts without models too: /health says ``models_loaded: false`` and
    ``/recommendations`` answers 503 with a hint."""
    try:
        engine = predictor.load_engine(get_settings().models_dir)
    except predictor.EngineNotLoaded as exc:
        log.warning("%s", exc)
        return None
    log.info("AI engine loaded: %s", engine.version)
    return engine


def create_app() -> FastAPI:
    app = FastAPI(
        title="TrAIn API",
        version=s.API_VERSION,
        summary="Backend de TrAIn: registro, historial, derivados (T13), Motor de IA (T14) y agente (T20).",
        description="Contrato en docs/api.md.",
        openapi_tags=TAGS,
        lifespan=lifespan,
    )
    for module in (system, catalog, auth_router, chat):
        app.include_router(module.router)
    # Data of a user with an account needs its token (app/auth: authorize).
    for module in (users, sessions, recommendations, progress, nutrition):
        app.include_router(module.router, dependencies=[Depends(auth.guard_user)])

    @app.exception_handler(Exception)
    async def internal_error(request: Request, exc: Exception) -> JSONResponse:
        log.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse({"detail": "Internal error"}, status_code=status.HTTP_500_INTERNAL_SERVER_ERROR)

    return app


app = create_app()
