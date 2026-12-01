from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, status

from app import repo
from app import schemas as s
from app.db import get_conn

router = APIRouter(prefix="/users", tags=["users"])
Conn = Annotated[psycopg.Connection, Depends(get_conn)]
NOT_FOUND = {404: {"model": s.ErrorResponse, "description": "Not found"}}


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
