"""Placeholder until the agent is connected: answers with a clear message, never an error."""

from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends

from app import repo
from app import schemas as s
from app.config import get_settings
from app.db import get_conn

router = APIRouter(tags=["chat"])
Conn = Annotated[psycopg.Connection, Depends(get_conn)]
NOT_FOUND = {404: {"model": s.ErrorResponse, "description": "Not found"}}


@router.post("/chat", response_model=s.ChatResponse, responses=NOT_FOUND)
def chat(data: s.ChatRequest, conn: Conn) -> s.ChatResponse:
    repo.require_user(conn, data.user_id)
    return s.ChatResponse(
        status="error",
        reply="El chat todavía no está disponible: el asistente se conectará en una próxima versión.",
        tools_used=[],
        messages_left_today=get_settings().max_messages_per_day,
    )
