from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends

from app import repo
from app import schemas as s
from app.db import get_conn

router = APIRouter(tags=["nutrition"])
Conn = Annotated[psycopg.Connection, Depends(get_conn)]
RESPONSES = {
    404: {"model": s.ErrorResponse, "description": "Not found"},
    409: {"model": s.ErrorResponse, "description": "No body weight"},
}


@router.get("/users/{user_id}/nutrition", response_model=s.Nutrition, responses=RESPONSES)
def get_nutrition(user_id: int, conn: Conn) -> s.Nutrition:
    """Hydration and macronutrients with `app/rules/nutrition.py` (T22): latest weight, goal,
    days per week and the user's usual session length."""
    return repo.get_nutrition(conn, user_id)
