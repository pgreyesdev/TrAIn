"""Sign-in (T25): accounts with email + password or Google, tokens and the access rule."""

from __future__ import annotations

import psycopg
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import auth

PROFILE = {"weight_kg": 70, "level": "principiante", "goal": "hipertrofia", "days_per_week": 3}


def register(
    client: TestClient, email: str = "ana@example.com", password: str = "clave-segura", **extra
) -> dict:
    body = {"email": email, "password": password, "profile": PROFILE, **extra}
    response = client.post("/auth/register", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


# --- Without a database -----------------------------------------------------------


def test_password_hash_roundtrip() -> None:
    stored = auth.hash_password("clave-segura")
    assert stored.startswith("scrypt$") and "clave-segura" not in stored
    assert auth.verify_password("clave-segura", stored)
    assert not auth.verify_password("otra-clave", stored)
    assert not auth.verify_password("clave-segura", None)
    assert not auth.verify_password("clave-segura", "basura")
    assert auth.hash_password("clave-segura") != stored  # random salt


def test_google_off_without_client_id() -> None:
    assert auth.google_verifier(()) is None


def test_google_verifier_rejects_garbage() -> None:
    verify = auth.google_verifier(("web.apps.googleusercontent.com",))
    with pytest.raises(HTTPException) as exc:
        verify("no-es-un-jwt")
    assert exc.value.status_code == 401


# --- Email and password -------------------------------------------------------------


def test_register_creates_user_with_program(db_client: TestClient) -> None:
    body = register(db_client, email="Ana@Example.com", name="Ana")
    assert body["status"] == "ok" and body["token"] and body["email"] == "ana@example.com"
    assert body["name"] == "Ana"
    user_id = body["user_id"]
    headers = bearer(body["token"])
    assert db_client.get(f"/users/{user_id}", headers=headers).json()["synthetic"] is False
    assert db_client.get(f"/users/{user_id}/program", headers=headers).status_code == 200
    me = db_client.get("/auth/me", headers=headers).json()
    assert me == {
        "user_id": user_id,
        "email": "ana@example.com",
        "name": "Ana",
        "has_password": True,
        "has_google": False,
    }


def test_register_twice_and_login(db_client: TestClient) -> None:
    first = register(db_client)
    again = db_client.post(
        "/auth/register", json={"email": "ANA@example.com", "password": "x" * 8, "profile": PROFILE}
    )
    assert again.status_code == 409
    ok = db_client.post("/auth/login", json={"email": "ana@example.com", "password": "clave-segura"})
    assert ok.status_code == 200 and ok.json()["user_id"] == first["user_id"]
    assert ok.json()["token"] != first["token"]
    bad = db_client.post("/auth/login", json={"email": "ana@example.com", "password": "otra-clave"})
    assert bad.status_code == 401 and bad.json()["detail"] == auth.BAD_CREDENTIALS
    unknown = db_client.post("/auth/login", json={"email": "nadie@example.com", "password": "clave-segura"})
    assert unknown.status_code == 401


@pytest.mark.parametrize(
    "body",
    [
        {"email": "no-es-correo", "password": "clave-segura", "profile": PROFILE},
        {"email": "ana@example.com", "password": "corta", "profile": PROFILE},
        {"email": "ana@example.com", "password": "clave-segura"},  # neither profile nor user_id
        {"email": "ana@example.com", "password": "clave-segura", "profile": PROFILE, "user_id": 1},
    ],
)
def test_register_validation(db_client: TestClient, body: dict) -> None:
    assert db_client.post("/auth/register", json=body).status_code == 422


def test_link_existing_app_profile(db_client: TestClient, conn: psycopg.Connection) -> None:
    user_id = db_client.post("/users", json=PROFILE).json()["id"]
    body = register(db_client, user_id=user_id, profile=None)
    assert body["user_id"] == user_id
    again = db_client.post(
        "/auth/register", json={"email": "otra@example.com", "password": "clave-segura", "user_id": user_id}
    )
    assert again.status_code == 409
    synthetic = db_client.post("/users", json=PROFILE).json()["id"]
    conn.execute("UPDATE usuario SET es_sintetico = TRUE WHERE id = %s", (synthetic,))
    conn.commit()
    demo = db_client.post(
        "/auth/register", json={"email": "demo@example.com", "password": "clave-segura", "user_id": synthetic}
    )
    assert demo.status_code == 409
    missing = db_client.post(
        "/auth/register", json={"email": "x@example.com", "password": "clave-segura", "user_id": 999}
    )
    assert missing.status_code == 404


def test_logout_revokes_token(db_client: TestClient) -> None:
    body = register(db_client)
    headers = bearer(body["token"])
    assert db_client.post("/auth/logout", headers=headers).status_code == 204
    assert db_client.get("/auth/me", headers=headers).status_code == 401
    assert db_client.get("/auth/me").status_code == 401
    assert db_client.post("/auth/logout").status_code == 204  # nothing to revoke


# --- Access rule --------------------------------------------------------------------


def test_account_data_needs_its_token(db_client: TestClient) -> None:
    ana = register(db_client)
    luis = register(db_client, email="luis@example.com")
    uid = ana["user_id"]
    urls = [
        f"/users/{uid}",
        f"/users/{uid}/program",
        f"/users/{uid}/sessions",
        f"/users/{uid}/progress?exercise_id=1",
        f"/users/{uid}/nutrition",
    ]
    for url in urls:
        assert db_client.get(url).status_code == 401, url
        assert db_client.get(url, headers=bearer(luis["token"])).status_code == 401, url
        assert db_client.get(url, headers=bearer("inventado")).status_code == 401, url
        assert db_client.get(url, headers=bearer(ana["token"])).status_code != 401, url
    assert db_client.delete("/sessions/1", params={"user_id": uid}).status_code == 401
    assert (
        db_client.delete("/sessions/1", params={"user_id": uid}, headers=bearer(ana["token"])).status_code
        == 404
    )
    chat = {"user_id": uid, "message": "hola", "history": []}
    assert db_client.post("/chat", json=chat).status_code == 401
    assert db_client.post("/chat", json=chat, headers=bearer(ana["token"])).json()["status"] == "no_api_key"
    session = {
        "user_id": uid,
        "program_id": 1,
        "program_day": 1,
        "date": "2026-12-01",
        "session_hardness": 2,
        "sets": [
            {"exercise_id": 1, "exercise_order": 1, "set_number": 1, "reps": 8, "load_kg": 40, "rpe": 8}
        ],
    }
    assert db_client.post("/sessions", json=session).status_code == 401


def test_users_without_account_stay_open(db_client: TestClient) -> None:
    user_id = db_client.post("/users", json=PROFILE).json()["id"]
    assert db_client.get(f"/users/{user_id}").status_code == 200
    assert db_client.get(f"/users/{user_id}/program").status_code == 200
    assert db_client.get("/users/999").status_code == 404


# --- Google -------------------------------------------------------------------------


def fake_google(claims: dict):
    def verify(id_token: str) -> dict:
        if id_token != "token-de-google-valido":
            raise HTTPException(401, auth.GOOGLE_BAD_TOKEN)
        return claims

    return verify


GOOGLE_CLAIMS = {"sub": "1234567890", "email": "Ana@gmail.com", "email_verified": True, "name": "Ana G."}


def test_google_off(db_client: TestClient) -> None:
    db_client.app.state.google_verifier = None
    response = db_client.post("/auth/google", json={"id_token": "token-de-google-valido"})
    assert response.status_code == 503 and response.json()["detail"] == auth.GOOGLE_OFF


def test_google_new_account_needs_profile(db_client: TestClient) -> None:
    db_client.app.state.google_verifier = fake_google(GOOGLE_CLAIMS)
    first = db_client.post("/auth/google", json={"id_token": "token-de-google-valido"}).json()
    assert first == {
        "status": "needs_profile",
        "token": None,
        "user_id": None,
        "email": "ana@gmail.com",
        "name": "Ana G.",
    }
    created = db_client.post(
        "/auth/google", json={"id_token": "token-de-google-valido", "profile": PROFILE}
    ).json()
    assert created["status"] == "ok" and created["token"] and created["user_id"]
    again = db_client.post("/auth/google", json={"id_token": "token-de-google-valido"}).json()
    assert again["status"] == "ok" and again["user_id"] == created["user_id"]
    me = db_client.get("/auth/me", headers=bearer(again["token"])).json()
    assert me["has_google"] and not me["has_password"] and me["email"] == "ana@gmail.com"
    # The Google account's email is taken for email sign-up.
    taken = db_client.post(
        "/auth/register", json={"email": "ana@gmail.com", "password": "clave-segura", "profile": PROFILE}
    )
    assert taken.status_code == 409


def test_google_links_email_account(db_client: TestClient) -> None:
    body = register(db_client, email="ana@gmail.com")
    db_client.app.state.google_verifier = fake_google(GOOGLE_CLAIMS)
    google = db_client.post("/auth/google", json={"id_token": "token-de-google-valido"}).json()
    assert google["status"] == "ok" and google["user_id"] == body["user_id"]
    me = db_client.get("/auth/me", headers=bearer(google["token"])).json()
    assert me["has_google"] and me["has_password"] and me["name"] == "Ana G."


def test_google_unverified_email_is_not_linked(db_client: TestClient) -> None:
    register(db_client, email="ana@gmail.com")
    db_client.app.state.google_verifier = fake_google({**GOOGLE_CLAIMS, "email_verified": False})
    first = db_client.post("/auth/google", json={"id_token": "token-de-google-valido"}).json()
    assert first["status"] == "needs_profile"


def test_google_bad_token(db_client: TestClient) -> None:
    db_client.app.state.google_verifier = fake_google(GOOGLE_CLAIMS)
    assert db_client.post("/auth/google", json={"id_token": "token-falsificado"}).status_code == 401


def test_auth_config(db_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.config import get_settings

    get_settings.cache_clear()
    monkeypatch.setenv(
        "GOOGLE_CLIENT_ID", "web.apps.googleusercontent.com, android.apps.googleusercontent.com"
    )
    try:
        assert db_client.get("/auth/config").json() == {"google_client_id": "web.apps.googleusercontent.com"}
        assert get_settings().google_client_ids == (
            "web.apps.googleusercontent.com",
            "android.apps.googleusercontent.com",
        )
    finally:
        monkeypatch.delenv("GOOGLE_CLIENT_ID")
        get_settings.cache_clear()
