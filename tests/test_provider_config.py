from fastapi import HTTPException

from boombuble import provider_config
from boombuble.api.routes_provider_configs import _validate_public_config
from boombuble.provider_config import (
    decrypt_secret,
    encrypt_secret,
    ensure_enabled,
    get_default_provider,
    masked_secret,
    provider_available,
    provider_runtime_snapshot,
)


def test_provider_secret_round_trip_is_not_plaintext():
    encrypted = encrypt_secret("sk-test-secret")
    assert encrypted != "sk-test-secret"
    assert decrypt_secret(encrypted) == "sk-test-secret"
    assert decrypt_secret(encrypted + "x") == ""


def test_provider_secret_masking():
    assert masked_secret("sk-123456789") == "sk-••••••••••••6789"
    assert masked_secret("") == ""


def test_database_provider_requires_successful_connection_test(monkeypatch):
    key = ("minimax", "image")
    config = {
        "provider": "minimax",
        "capability": "image",
        "enabled": True,
        "version": 7,
        "api_key": "sk-test",
        "base_url": "https://api.example.test/v1",
        "default_model": "image-01",
        "config": {},
        "last_test_status": "failed",
    }
    monkeypatch.setitem(provider_config._OVERRIDES, key, config)
    assert provider_available("minimax", "image") is False
    assert get_default_provider("image", "volcengine") == "volcengine"
    config["is_default"] = True
    try:
        ensure_enabled("minimax", "image")
    except RuntimeError as exc:
        assert "not tested" in str(exc)
    else:
        raise AssertionError("untested database provider should not execute")
    config["last_test_status"] = "success"
    assert provider_available("minimax", "image") is True
    assert get_default_provider("image", "volcengine") == "minimax"
    ensure_enabled("minimax", "image")


def test_runtime_snapshot_contains_version_but_no_credentials(monkeypatch):
    monkeypatch.setitem(
        provider_config._OVERRIDES,
        ("minimax", "video"),
        {
            "provider": "minimax",
            "capability": "video",
            "enabled": True,
            "is_default": True,
            "version": 4,
            "api_key": "sk-never-persist-this",
            "base_url": "https://api.example.test/v1",
            "default_model": "video-01",
            "config": {},
            "last_test_status": "success",
        },
    )
    snapshot = provider_runtime_snapshot()
    assert snapshot["video"] == {
        "provider": "minimax",
        "model": "video-01",
        "config_version": 4,
        "source": "database",
    }
    assert "sk-never-persist-this" not in str(snapshot)


def test_plaintext_extension_config_rejects_secret_fields():
    _validate_public_config({"region": "ap-guangzhou", "version": "2023-09-01"})
    try:
        _validate_public_config({"nested": {"access_token": "do-not-store"}})
    except HTTPException as exc:
        assert exc.status_code == 422
    else:
        raise AssertionError("secret-like config key should be rejected")
