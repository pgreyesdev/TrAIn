import datetime as dt
from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, Query

from app import repo
from app import schemas as s
from app.db import get_conn

router = APIRouter(tags=["progress"])
Conn = Annotated[psycopg.Connection, Depends(get_conn)]
NOT_FOUND = {404: {"model": s.ErrorResponse, "description": "Not found"}}


@router.get("/users/{user_id}/progress", response_model=s.Progress, responses=NOT_FOUND)
def get_progress(
    user_id: int,
    conn: Conn,
    exercise_id: Annotated[int, Query()],
    date_from: Annotated[dt.date | None, Query(alias="from")] = None,
    date_to: Annotated[dt.date | None, Query(alias="to")] = None,
) -> s.Progress:
    """Points from `rendimiento_ejercicio`, oldest first."""
    return repo.get_progress(conn, user_id, exercise_id, date_from, date_to)
