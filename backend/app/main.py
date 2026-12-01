"""TrAIn backend (T13): FastAPI over PostgreSQL with the T03 contract.

Run from ``backend/`` (with the DB of ``docker-compose.yml`` up)::

    uvicorn app.main:app --reload --port 8000

Same routes and models as ``app/mock.py``; the models come from ``app/schemas.py``.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from app import schemas as s
from app.config import get_settings
from app.db import create_pool
from app.mock import TAGS
from app.routers import catalog, chat, progress, recommendations, sessions, system, users

log = logging.getLogger("app")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    pool = getattr(app.state, "pool", None)
    owns_pool = pool is None
    if owns_pool:  # tests may install their own pool
        pool = create_pool(get_settings().database_url)
        pool.open(wait=False)
        app.state.pool = pool
    try:
        yield
    finally:
        if owns_pool:
            pool.close()
            del app.state.pool


def create_app() -> FastAPI:
    app = FastAPI(
        title="TrAIn API",
        version=s.API_VERSION,
        summary="Backend de TrAIn: registro, historial y derivados (T13).",
        description="Contrato en docs/api.md. Recomendaciones (T14) y chat todavía sin conectar.",
        openapi_tags=TAGS,
        lifespan=lifespan,
    )
    for module in (system, catalog, users, sessions, recommendations, progress, chat):
        app.include_router(module.router)

    @app.exception_handler(Exception)
    async def internal_error(request: Request, exc: Exception) -> JSONResponse:
        log.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse({"detail": "Error interno"}, status_code=status.HTTP_500_INTERNAL_SERVER_ERROR)

    return app


app = create_app()
