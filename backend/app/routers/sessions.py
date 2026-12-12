import datetime as dt
from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, Query, Request, Response, status

from app import auth, derived, repo
from app import schemas as s
from app.db import get_conn

router = APIRouter(tags=["sessions"])
Conn = Annotated[psycopg.Connection, Depends(get_conn)]
RESPONSES = {
    404: {"model": s.ErrorResponse, "description": "Not found"},
    409: {"model": s.ErrorResponse, "description": "Duplicate session"},
}


@router.post("/sessions", response_model=s.Session, status_code=status.HTTP_201_CREATED, responses=RESPONSES)
def create_session(data: s.SessionCreate, request: Request, conn: Conn) -> s.Session:
    """Saves the session and recomputes layer 3 (`rendimiento_ejercicio`, `estado_diario`)
    with `simulador/derivados.py`, all in one transaction."""
    auth.authorize(request, conn, data.user_id)
    session_id = repo.insert_session(conn, data)
    derived.update_after_session(conn, session_id, data.user_id)
    (session,) = repo.list_sessions(conn, data.user_id, session_ids=[session_id], limit=1)
    return session


@router.get("/users/{user_id}/sessions", response_model=list[s.Session], responses=RESPONSES)
def list_sessions(
    user_id: int,
    conn: Conn,
    date_from: Annotated[dt.date | None, Query(alias="from")] = None,
    date_to: Annotated[dt.date | None, Query(alias="to")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 20,
) -> list[s.Session]:
    repo.require_user(conn, user_id)
    return repo.list_sessions(conn, user_id, date_from, date_to, limit)


@router.delete(
    "/sessions/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    responses={404: RESPONSES[404]},
)
def delete_session(
    session_id: int,
    user_id: Annotated[int, Query(description="Owner of the session; another user's session is a 404")],
    conn: Conn,
) -> Response:
    """Deletes a session logged by mistake (its sets and `rendimiento_ejercicio` rows go with it)
    and rebuilds the user's `estado_diario`, all in one transaction."""
    repo.delete_session(conn, user_id, session_id)
    derived.update_daily_state(conn, user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
