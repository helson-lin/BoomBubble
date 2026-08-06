from __future__ import annotations

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from boombuble.api import csrf
from boombuble.config import Settings


def _request(method: str, origin: str | None = None) -> Request:
    headers = []
    if origin is not None:
        headers.append((b"origin", origin.encode()))
    return Request(
        {
            "type": "http",
            "method": method,
            "scheme": "http",
            "server": ("testserver", 80),
            "path": "/api/v1/auth/login",
            "query_string": b"",
            "headers": headers,
        }
    )


@pytest.mark.asyncio
async def test_csrf_allows_same_origin_and_configured_dashboard(monkeypatch):
    settings = Settings(_env_file=None, cors_origins="http://localhost:5180")
    monkeypatch.setattr(csrf, "get_settings", lambda: settings)

    await csrf.require_csrf_origin(_request("POST", "http://testserver"))
    await csrf.require_csrf_origin(_request("POST", "http://localhost:5180"))


@pytest.mark.asyncio
async def test_csrf_rejects_untrusted_origin(monkeypatch):
    settings = Settings(_env_file=None, cors_origins="http://localhost:5180")
    monkeypatch.setattr(csrf, "get_settings", lambda: settings)

    with pytest.raises(HTTPException, match="cross-origin"):
        await csrf.require_csrf_origin(_request("POST", "https://evil.example"))


def test_production_rejects_default_bootstrap_secrets():
    with pytest.raises(ValueError, match="AUTH_PASSWORD"):
        Settings(
            _env_file=None,
            app_env="prod",
            auth_password="boombuble-dev",
            auth_secret="custom-secret",
        )
    with pytest.raises(ValueError, match="AUTH_SECRET"):
        Settings(
            _env_file=None,
            app_env="production",
            auth_password="custom-password",
            auth_secret="boombuble-local-session-secret-change-me",
        )
