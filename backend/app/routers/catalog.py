from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends

from app import repo
from app import schemas as s
from app.db import get_conn

router = APIRouter(prefix="/catalog", tags=["catalog"])
Conn = Annotated[psycopg.Connection, Depends(get_conn)]


@router.get("/exercises", response_model=list[s.Exercise])
def list_exercises(conn: Conn) -> list[s.Exercise]:
    return repo.list_exercises(conn)


@router.get("/muscle-groups", response_model=list[s.MuscleGroup])
def list_muscle_groups(conn: Conn) -> list[s.MuscleGroup]:
    return repo.list_muscle_groups(conn)


@router.get("/splits", response_model=list[s.SplitOption])
def list_splits() -> list[s.SplitOption]:
    """Splits the routine generator can build and their days per week (T26)."""
    return s.split_options()
