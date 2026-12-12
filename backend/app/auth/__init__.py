"""Accounts and sign-in (T25): email + password or Google, each account tied to one `usuario`.

- Passwords are hashed with scrypt (standard library) and a random salt.
- Sessions are opaque random tokens; only their SHA-256 is stored (`token_sesion`), so they
  survive restarts of the API and ``POST /auth/logout`` revokes them. No extra secret to set.
- Google: the app gets an ID token with Credential Manager and the backend checks its
  signature (Google's public keys), issuer, expiry and audience (``GOOGLE_CLIENT_ID``).

Access rule (``authorize``): the data of a user **with** an account needs that account's
token (``Authorization: Bearer ...``); users without an account (the synthetic demo users and
profiles created before sign-in existed) stay open, as in the MVP.
"""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import logging
import secrets
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any

import psycopg
from fastapi import Depends, HTTPException, Request, status
from psycopg_pool import ConnectionPool

from app import repo
from app import schemas as s
from app.db import fetch_one, get_conn

log = logging.getLogger(__name__)

SCHEMA_SQL = Path(__file__).with_name("schema.sql")
TOKEN_DAYS = 90
GOOGLE_CERTS_URL = "https://www.googleapis.com/oauth2/v3/certs"
GOOGLE_ISSUERS = ("accounts.google.com", "https://accounts.google.com")

SIGN_IN_REQUIRED = "Inicia sesión para ver los datos de este usuario"
BAD_CREDENTIALS = "Correo o contraseña incorrectos"
EMAIL_TAKEN = "Ya hay una cuenta con ese correo: inicia sesión"
GOOGLE_OFF = "El inicio de sesión con Google no está configurado en el servidor"
GOOGLE_BAD_TOKEN = "No se pudo comprobar la cuenta de Google. Inténtalo de nuevo"

# --- Schema ------------------------------------------------------------------


def ensure_schema(conn: psycopg.Connection) -> None:
    """Creates `cuenta` and `token_sesion` if missing (idempotent)."""
    conn.execute(SCHEMA_SQL.read_text(encoding="utf-8"))


def ensure_schema_on_start(pool: ConnectionPool) -> None:
    """Best effort at startup: if the DB is down or has no `usuario` yet, the first auth
    request tries again (``_ready``)."""
    try:
        with pool.connection(timeout=5) as conn:
            ensure_schema(conn)
    except Exception as exc:  # noqa: BLE001 - the API must start without the DB
        log.warning("Auth tables not checked at startup: %s", exc)


_schema_ready = False


def _ready(conn: psycopg.Connection) -> None:
    global _schema_ready
    if not _schema_ready:
        ensure_schema(conn)
        _schema_ready = True


# --- Passwords -----------------------------------------------------------------

_SCRYPT = {"n": 2**14, "r": 8, "p": 1}


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, dklen=32, **_SCRYPT)
    return f"scrypt${_SCRYPT['n']}${_SCRYPT['r']}${_SCRYPT['p']}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        return False
    try:
        algo, n, r, p, salt, digest = stored.split("$")
        if algo != "scrypt":
            return False
        expected = base64.b64decode(digest)
        actual = hashlib.scrypt(
            password.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p), dklen=len(expected)
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


# --- Tokens --------------------------------------------------------------------


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def issue_token(conn: psycopg.Connection, account_id: int) -> str:
    token = secrets.token_urlsafe(32)
    conn.execute(
        "INSERT INTO token_sesion (token_hash, cuenta_id, expira_en) VALUES (%s, %s, now() + %s)",
        (_token_hash(token), account_id, dt.timedelta(days=TOKEN_DAYS)),
    )
    return token


def bearer_token(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    return token.strip() or None if scheme.lower() == "bearer" else None


def account_for_token(conn: psycopg.Connection, token: str | None) -> dict | None:
    if not token:
        return None
    _ready(conn)
    return fetch_one(
        conn,
        """
        SELECT c.* FROM token_sesion t JOIN cuenta c ON c.id = t.cuenta_id
        WHERE t.token_hash = %s AND t.expira_en > now()
        """,
        (_token_hash(token),),
    )


def current_account(request: Request, conn: psycopg.Connection) -> dict:
    account = account_for_token(conn, bearer_token(request))
    if account is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Sesión no válida o caducada: inicia sesión de nuevo"
        )
    return account


def revoke_token(conn: psycopg.Connection, token: str | None) -> None:
    if token:
        conn.execute("DELETE FROM token_sesion WHERE token_hash = %s", (_token_hash(token),))


def authorize(request: Request, conn: psycopg.Connection, user_id: int) -> None:
    """401 if ``user_id`` has an account and the request does not carry its token."""
    _ready(conn)
    owner = fetch_one(conn, "SELECT id FROM cuenta WHERE usuario_id = %s", (user_id,))
    if owner is None:
        return
    account = account_for_token(conn, bearer_token(request))
    if account is None or account["id"] != owner["id"]:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, SIGN_IN_REQUIRED)


# --- Accounts ------------------------------------------------------------------


def _response(conn: psycopg.Connection, account: dict) -> s.AuthResponse:
    return s.AuthResponse(
        status=s.AuthStatus.ok,
        token=issue_token(conn, account["id"]),
        user_id=account["usuario_id"],
        email=account["email"],
        name=account["nombre"],
    )


def to_account(account: dict) -> s.Account:
    return s.Account(
        user_id=account["usuario_id"],
        email=account["email"],
        name=account["nombre"],
        has_password=account["password_hash"] is not None,
        has_google=account["google_sub"] is not None,
    )


def _user_for_new_account(conn: psycopg.Connection, profile: s.UserCreate | None, user_id: int | None) -> int:
    """New user from ``profile``, or an existing app profile without an account."""
    if profile is not None:
        return repo.create_user(conn, profile).id
    assert user_id is not None
    user = repo.get_user(conn, user_id)
    if user.synthetic:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Los usuarios de demo no se pueden vincular a una cuenta"
        )
    if fetch_one(conn, "SELECT 1 FROM cuenta WHERE usuario_id = %s", (user_id,)):
        raise HTTPException(status.HTTP_409_CONFLICT, f"El usuario {user_id} ya tiene una cuenta")
    return user_id


def _by_email(conn: psycopg.Connection, email: str) -> dict | None:
    return fetch_one(conn, "SELECT * FROM cuenta WHERE email = %s", (email.strip().lower(),))


def register(conn: psycopg.Connection, data: s.RegisterRequest) -> s.AuthResponse:
    _ready(conn)
    email = data.email.strip().lower()
    if _by_email(conn, email):
        raise HTTPException(status.HTTP_409_CONFLICT, EMAIL_TAKEN)
    user_id = _user_for_new_account(conn, data.profile, data.user_id)
    account = fetch_one(
        conn,
        "INSERT INTO cuenta (usuario_id, email, password_hash, nombre) VALUES (%s, %s, %s, %s) RETURNING *",
        (user_id, email, hash_password(data.password), (data.name or "").strip() or None),
    )
    return _response(conn, account)


def login(conn: psycopg.Connection, data: s.LoginRequest) -> s.AuthResponse:
    _ready(conn)
    account = _by_email(conn, data.email)
    if account is None or not verify_password(data.password, account["password_hash"]):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, BAD_CREDENTIALS)
    return _response(conn, account)


GoogleVerifier = Callable[[str], dict[str, Any]]


def google_login(
    conn: psycopg.Connection, data: s.GoogleLoginRequest, verify: GoogleVerifier
) -> s.AuthResponse:
    """Signs in with Google; links to an email account with the same verified address; with an
    unknown Google account and no profile, answers ``needs_profile``."""
    _ready(conn)
    claims = verify(data.id_token)
    sub = str(claims["sub"])
    email = (claims.get("email") or "").strip().lower() or None
    verified = bool(claims.get("email_verified")) and email is not None
    name = claims.get("name") or claims.get("given_name")

    account = fetch_one(conn, "SELECT * FROM cuenta WHERE google_sub = %s", (sub,))
    if account is None and verified:
        account = _by_email(conn, email)
        if account is not None:
            account = fetch_one(
                conn,
                "UPDATE cuenta SET google_sub = %s, nombre = coalesce(nombre, %s) WHERE id = %s RETURNING *",
                (sub, name, account["id"]),
            )
    if account is not None:
        return _response(conn, account)

    if data.profile is None and data.user_id is None:
        return s.AuthResponse(
            status=s.AuthStatus.needs_profile, token=None, user_id=None, email=email, name=name
        )
    user_id = _user_for_new_account(conn, data.profile, data.user_id)
    account = fetch_one(
        conn,
        "INSERT INTO cuenta (usuario_id, email, google_sub, nombre) VALUES (%s, %s, %s, %s) RETURNING *",
        (user_id, email if verified else None, sub, name),
    )
    return _response(conn, account)


def google_verifier(client_ids: tuple[str, ...]) -> GoogleVerifier | None:
    """Checks a Google ID token with PyJWT and Google's public keys (cached by PyJWKClient)."""
    if not client_ids:
        return None
    import jwt  # PyJWT[crypto]

    jwks = jwt.PyJWKClient(GOOGLE_CERTS_URL, cache_keys=True, lifespan=6 * 3600)

    def verify(id_token: str) -> dict[str, Any]:
        try:
            key = jwks.get_signing_key_from_jwt(id_token)
            claims = jwt.decode(
                id_token,
                key.key,
                algorithms=["RS256"],
                audience=list(client_ids),
                options={"require": ["exp", "iss", "aud", "sub"]},
                leeway=60,
            )
        except jwt.PyJWTError as exc:
            log.info("Rejected Google ID token: %s", exc)
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, GOOGLE_BAD_TOKEN) from exc
        if claims.get("iss") not in GOOGLE_ISSUERS:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, GOOGLE_BAD_TOKEN)
        return claims

    return verify


def guard_user(request: Request, conn: Annotated[psycopg.Connection, Depends(get_conn)]) -> None:
    """Router dependency: applies ``authorize`` to the ``user_id`` of the path or the query."""
    raw = request.path_params.get("user_id") or request.query_params.get("user_id")
    if raw is not None and str(raw).isdigit():
        authorize(request, conn, int(raw))
