"""Sign-in (T25): ``/auth/*``. Logic and access rule in ``app/auth``."""

from __future__ import annotations

from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from app import auth
from app import schemas as s
from app.config import get_settings
from app.db import get_conn

router = APIRouter(prefix="/auth", tags=["auth"])
Conn = Annotated[psycopg.Connection, Depends(get_conn)]
ERRORS = {
    401: {"model": s.ErrorResponse, "description": "Wrong credentials or invalid token"},
    404: {"model": s.ErrorResponse, "description": "Not found"},
    409: {"model": s.ErrorResponse, "description": "Email already registered or user already linked"},
}


def get_google_verifier(request: Request) -> auth.GoogleVerifier | None:
    """Created on first use from ``GOOGLE_CLIENT_ID``; tests install their own."""
    if not hasattr(request.app.state, "google_verifier"):
        request.app.state.google_verifier = auth.google_verifier(get_settings().google_client_ids)
    return request.app.state.google_verifier


@router.get("/config", response_model=s.AuthConfig)
def auth_config() -> s.AuthConfig:
    ids = get_settings().google_client_ids
    return s.AuthConfig(google_client_id=ids[0] if ids else None)


@router.post(
    "/register", response_model=s.AuthResponse, status_code=status.HTTP_201_CREATED, responses=ERRORS
)
def register(data: s.RegisterRequest, conn: Conn) -> s.AuthResponse:
    """Creates the account and its user (``profile``) or links an app profile (``user_id``)."""
    return auth.register(conn, data)


@router.post("/login", response_model=s.AuthResponse, responses=ERRORS)
def login(data: s.LoginRequest, conn: Conn) -> s.AuthResponse:
    return auth.login(conn, data)


@router.post(
    "/google",
    response_model=s.AuthResponse,
    responses={**ERRORS, 503: {"model": s.ErrorResponse, "description": "GOOGLE_CLIENT_ID not set"}},
)
def google(data: s.GoogleLoginRequest, request: Request, conn: Conn) -> s.AuthResponse:
    """Signs in with a Google ID token; ``needs_profile`` the first time if no profile is sent."""
    verify = get_google_verifier(request)
    if verify is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, auth.GOOGLE_OFF)
    return auth.google_login(conn, data, verify)


@router.get("/me", response_model=s.Account, responses=ERRORS)
def me(request: Request, conn: Conn) -> s.Account:
    """Account of the ``Authorization: Bearer`` token."""
    return auth.to_account(auth.current_account(request, conn))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
def logout(request: Request, conn: Conn) -> Response:
    auth.revoke_token(conn, auth.bearer_token(request))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
