from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, Query, status

from app import repo
from app import schemas as s
from app.db import get_conn

router = APIRouter(prefix="/users", tags=["users"])
Conn = Annotated[psycopg.Connection, Depends(get_conn)]
NOT_FOUND = {404: {"model": s.ErrorResponse, "description": "Not found"}}


@router.get("", response_model=list[s.UserSummary])
def list_users(
    conn: Conn,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[s.UserSummary]:
    """Users by id with their number of sessions, for the user picker of the app (no login in
    the MVP: a future login would return only the signed-in user)."""
    return repo.list_users(conn, limit, offset)


@router.post("", response_model=s.User, status_code=status.HTTP_201_CREATED)
def create_user(data: s.UserCreate, conn: Conn) -> s.User:
    """Creates the user, stores the weight in `medida_corporal` and builds the program."""
    return repo.create_user(conn, data)


@router.get("/{user_id}", response_model=s.User, responses=NOT_FOUND)
def get_user(user_id: int, conn: Conn) -> s.User:
    return repo.get_user(conn, user_id)


@router.get("/{user_id}/program", response_model=s.Program, responses=NOT_FOUND)
def get_program(user_id: int, conn: Conn) -> s.Program:
    return repo.get_program(conn, user_id)


@router.post(
    "/{user_id}/program",
    response_model=s.Program,
    status_code=status.HTTP_201_CREATED,
    responses=NOT_FOUND,
)
def generate_program(user_id: int, data: s.ProgramGenerate, conn: Conn) -> s.Program:
    """Builds a new routine automatically with the chosen split and days (T26). The previous
    program is kept, inactive, so past sessions still point to it."""
    return repo.generate_program(conn, user_id, data)


@router.put("/{user_id}/program", response_model=s.Program, responses=NOT_FOUND)
def update_program(user_id: int, data: s.ProgramUpdate, conn: Conn) -> s.Program:
    """Saves the routine edited by the user (exercises, order, sets, reps and RPE per day) as
    a new version (T26). Day N is ``days[N-1]``; the order is the position in the list."""
    return repo.update_program(conn, user_id, data)
