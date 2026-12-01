"""Placeholder until T14 connects the AI engine: same path and parameters as the contract."""

import datetime as dt
from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, status

from app import repo
from app import schemas as s
from app.db import get_conn

router = APIRouter(tags=["recommendations"])
Conn = Annotated[psycopg.Connection, Depends(get_conn)]
RESPONSES = {
    404: {"model": s.ErrorResponse, "description": "Not found"},
    503: {"model": s.ErrorResponse, "description": "AI engine not available"},
}
NOT_READY = "El Motor de IA todavía no está conectado al backend (T14). Usa el servidor simulado."


@router.get("/users/{user_id}/recommendations", response_model=s.Recommendation, responses=RESPONSES)
def get_recommendations(
    user_id: int,
    conn: Conn,
    date: Annotated[dt.date | None, Query(description="Default: today")] = None,
    program_day: Annotated[int | None, Query(ge=1, le=7, description="Default: program next_day")] = None,
    sleep: Annotated[int | None, Query(ge=1, le=3)] = None,
    body: Annotated[int | None, Query(ge=1, le=3)] = None,
    energy: Annotated[int | None, Query(ge=1, le=3)] = None,
    extra_activity: Annotated[int | None, Query(ge=0, le=2)] = None,
    pain: Annotated[bool | None, Query()] = None,
    pain_zone_id: Annotated[int | None, Query(ge=1)] = None,
) -> s.Recommendation:
    repo.require_user(conn, user_id)
    raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, NOT_READY)
