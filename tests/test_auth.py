from __future__ import annotations

from uuid import UUID, uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.sql import Select

from boombuble.api import auth
from boombuble.api.deps import session_dep
from boombuble.api.main import app
from boombuble.config import Settings, get_settings
from boombuble.db.models import AuditLog, User, UserSession
from boombuble.security import hash_password


class InMemoryAuthSession:
    """Small async-session double for auth tests without a Postgres service."""

    def __init__(self, users: list[User]):
        self.users = users
        self.sessions: list[UserSession] = []
        self.audit_logs: list[AuditLog] = []

    async def scalar(self, statement: Select):
        entity = statement.column_descriptions[0].get("entity")
        params = statement.compile().params
        if entity is UserSession:
            token_hash = next(
                (value for key, value in params.items() if "token_hash" in key),
                None,
            )
            return next((row for row in self.sessions if row.token_hash == token_hash), None)
        if entity is AuditLog:
            return None
        where = statement.whereclause
        if where is None:
            return self.users[0].id if self.users else None
        username = next(
            (value for key, value in params.items() if "username" in key),
            getattr(getattr(where, "right", None), "value", None),
        )
        email = next((value for key, value in params.items() if "email" in key), None)
        return next(
            (
                user
                for user in self.users
                if user.username == username or (email is not None and user.email == email)
            ),
            None,
        )

    async def get(self, model: type[User], user_id: UUID):
        if model is User:
            return next((user for user in self.users if user.id == user_id), None)
        return None

    async def execute(self, *_args, **_kwargs):
        return None

    def add(self, row) -> None:
        if isinstance(row, User):
            self.users.append(row)
        elif isinstance(row, UserSession):
            self.sessions.append(row)
        elif isinstance(row, AuditLog):
            self.audit_logs.append(row)

    async def commit(self) -> None:
        return None

    async def flush(self) -> None:
        for row in [*self.users, *self.sessions, *self.audit_logs]:
            if getattr(row, "id", None) is None:
                row.id = uuid4()


def test_first_configured_login_bootstraps_empty_database(auth_session):
    settings = get_settings()
    auth_session.users.clear()

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/auth/login",
            json={
                "username": settings.auth_username,
                "password": settings.auth_password,
            },
        )

    assert response.status_code == 200
    assert len(auth_session.users) == 1
    assert len(auth_session.sessions) == 1
    assert len(auth_session.audit_logs) == 1
    assert auth_session.users[0].password_hash != settings.auth_password


@pytest.fixture
def auth_session(monkeypatch):
    settings = get_settings().model_copy(update={"turnstile_secret_key": ""})
    monkeypatch.setattr(auth, "get_settings", lambda: settings)
    session = InMemoryAuthSession(
        [
            User(
                id=uuid4(),
                username=settings.auth_username,
                password_hash=hash_password("database-only-password"),
                role="admin",
                is_active=True,
            )
        ]
    )

    async def override_session():
        yield session

    app.dependency_overrides[session_dep] = override_session
    try:
        yield session
    finally:
        app.dependency_overrides.pop(session_dep, None)


def test_login_reads_database_hash_and_me_resolves_user(auth_session):
    settings = get_settings()
    with TestClient(app) as client:
        failed = client.post(
            "/api/v1/auth/login",
            json={
                "username": settings.auth_username,
                "password": settings.auth_password,
            },
        )
        assert failed.status_code == 401

        response = client.post(
            "/api/v1/auth/login",
            json={
                "username": settings.auth_username,
                "password": "database-only-password",
            },
        )
        assert response.status_code == 200
        cookie = response.headers.get("set-cookie", "")
        assert "boombuble_session=" in cookie
        assert "HttpOnly" in cookie

        me = client.get("/api/v1/auth/me")
        assert me.status_code == 200
        assert me.json()["user"]["username"] == settings.auth_username

        logout = client.post("/api/v1/auth/logout")
        assert logout.status_code == 204
        assert client.get("/api/v1/auth/me").status_code == 401
        assert auth_session.sessions[0].revoked_at is not None


def test_login_accepts_normalized_email_identifier(auth_session):
    auth_session.users[0].email = "admin@example.com"
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/auth/login",
            json={
                "username": "ADMIN@EXAMPLE.COM",
                "password": "database-only-password",
            },
        )

    assert response.status_code == 200
    assert response.json()["user"]["email"] == "admin@example.com"


def test_production_environment_sets_secure_session_cookie(auth_session, monkeypatch):
    settings = Settings(
        _env_file=None,
        app_env="production",
        auth_password="a-strong-password",
        auth_secret="a" * 32,
        provider_config_secret="b" * 32,
    )
    monkeypatch.setattr(auth, "get_settings", lambda: settings)

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/auth/login",
            headers={"x-forwarded-proto": "https"},
            json={
                "username": get_settings().auth_username,
                "password": "database-only-password",
            },
        )
        logout_response = client.post("/api/v1/auth/logout", headers={"x-forwarded-proto": "https"})

    assert response.status_code == 200
    assert "Secure" in response.headers.get("set-cookie", "")
    assert "Secure" in logout_response.headers.get("set-cookie", "")


def test_production_http_request_does_not_mark_session_cookie_secure(auth_session, monkeypatch):
    settings = Settings(
        _env_file=None,
        app_env="production",
        auth_password="a-strong-password",
        auth_secret="a" * 32,
        provider_config_secret="b" * 32,
    )
    monkeypatch.setattr(auth, "get_settings", lambda: settings)

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/auth/login",
            json={
                "username": get_settings().auth_username,
                "password": "database-only-password",
            },
        )

    assert response.status_code == 200
    assert "Secure" not in response.headers.get("set-cookie", "")


def test_explicit_cookie_security_setting_overrides_production_default(auth_session, monkeypatch):
    settings = Settings(
        _env_file=None,
        app_env="production",
        auth_password="a-strong-password",
        auth_secret="a" * 32,
        provider_config_secret="b" * 32,
        auth_cookie_secure=False,
    )
    monkeypatch.setattr(auth, "get_settings", lambda: settings)

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/auth/login",
            json={
                "username": get_settings().auth_username,
                "password": "database-only-password",
            },
        )

    assert response.status_code == 200
    assert "Secure" not in response.headers.get("set-cookie", "")


def test_turnstile_requires_and_validates_token(auth_session, monkeypatch):
    settings = Settings(
        _env_file=None,
        auth_password="a-strong-password",
        auth_secret="a" * 32,
        provider_config_secret="b" * 32,
        turnstile_secret_key="turnstile-secret",
    )
    monkeypatch.setattr(auth, "get_settings", lambda: settings)

    with TestClient(app) as client:
        missing = client.post(
            "/api/v1/auth/login",
            json={"username": settings.auth_username, "password": "database-only-password"},
        )
        assert missing.status_code == 400

        class TurnstileClient:
            def __init__(self, *args, **kwargs):
                self.calls: list[dict] = []

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_args):
                return None

            async def post(self, url, *, data):
                self.calls.append({"url": url, "data": data})
                return httpx.Response(200, json={"success": True})

        monkeypatch.setattr(auth.httpx, "AsyncClient", TurnstileClient)
        valid = client.post(
            "/api/v1/auth/login",
            json={
                "username": settings.auth_username,
                "password": "database-only-password",
                "turnstile_token": "token-value",
            },
        )
        assert valid.status_code == 200


def test_protected_api_rejects_anonymous_requests():
    with TestClient(app) as client:
        response = client.get("/api/v1/media-models")
    assert response.status_code == 401


def test_disabled_database_user_cannot_use_existing_session(auth_session):
    settings = get_settings()
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/auth/login",
            json={
                "username": settings.auth_username,
                "password": "database-only-password",
            },
        )
        assert response.status_code == 200

        auth_session.users[0].is_active = False
        assert client.get("/api/v1/auth/me").status_code == 401
