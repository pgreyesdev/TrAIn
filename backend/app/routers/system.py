from fastapi import APIRouter, Request

from app import schemas as s
from app.config import get_settings
from app.db import ping

router = APIRouter(tags=["system"])


@router.get("/health", response_model=s.Health)
def health(request: Request) -> s.Health:
    engine = getattr(request.app.state, "engine", None)
    return s.Health(
        status="ok",
        api_version=s.API_VERSION,
        database=ping(request.app.state.pool),
        models_loaded=engine is not None,
        model_version=None if engine is None else engine.version,
        llm_configured=get_settings().llm_configured,
    )
