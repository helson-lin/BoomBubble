"""Regression tests for extensible password and OAuth identity storage."""

from __future__ import annotations

import importlib.util
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import sqlalchemy as sa

from boombuble.api.routes_admin import UserItem
from boombuble.db.models import User, UserIdentity, UserPasswordCredential
from boombuble.security import hash_password, verify_password

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "alembic" / "versions" / "020_user_identity_architecture.py"


class _OperationsRecorder:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []

    def __getattr__(self, name: str):
        def record(*args: Any, **kwargs: Any) -> None:
            self.calls.append((name, args, kwargs))

        return record


def _load_migration():
    spec = importlib.util.spec_from_file_location("user_identity_architecture_020", MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_migration_separates_passwords_and_creates_external_identities(monkeypatch):
    migration = _load_migration()
    recorder = _OperationsRecorder()
    monkeypatch.setattr(migration, "op", recorder)

    migration.upgrade()

    created_tables = [call[1][0] for call in recorder.calls if call[0] == "create_table"]
    assert created_tables == ["user_password_credentials", "user_identities"]
    added_user_columns = {
        call[1][1].name
        for call in recorder.calls
        if call[0] == "add_column" and call[1][0] == "users"
    }
    assert added_user_columns == {
        "display_name",
        "avatar_url",
        "email_verified_at",
        "last_login_at",
    }
    execute_index = next(index for index, call in enumerate(recorder.calls) if call[0] == "execute")
    drop_password_index = next(
        index
        for index, call in enumerate(recorder.calls)
        if call[0] == "drop_column" and call[1] == ("users", "password_hash")
    )
    assert execute_index < drop_password_index


def test_password_hash_is_stored_outside_user_profile_with_compatibility_accessor():
    password_hash = hash_password("a-secure-password")
    user = User(username="password-user", password_hash=password_hash, role="user")

    assert "password_hash" not in User.__table__.columns
    assert isinstance(user.password_credential, UserPasswordCredential)
    assert verify_password("a-secure-password", user.password_hash or "")
    assert user.auth_providers == ["password"]

    replacement_hash = hash_password("replacement-password")
    user.password_hash = replacement_hash
    assert user.password_credential.password_hash == replacement_hash


def test_external_identities_use_provider_subjects_and_expose_profile_metadata():
    now = datetime.now(UTC)
    user = User(
        id=uuid.uuid4(),
        username="social-user",
        email="social@example.com",
        display_name="Social User",
        avatar_url="https://cdn.example/avatar.png",
        email_verified_at=now,
        role="user",
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    user.identities.extend(
        [
            UserIdentity(provider="google", provider_subject="google-subject"),
            UserIdentity(provider="github", provider_subject="123456"),
        ]
    )

    assert user.password_hash is None
    assert user.auth_providers == ["github", "google"]
    assert {"provider", "provider_subject", "provider_email", "avatar_url"}.issubset(
        UserIdentity.__table__.columns.keys()
    )
    assert "access_token" not in UserIdentity.__table__.columns

    unique_constraints = {
        constraint.name
        for constraint in UserIdentity.__table__.constraints
        if isinstance(constraint, sa.UniqueConstraint)
    }
    assert "uq_user_identities_provider_subject" in unique_constraints

    payload = UserItem.model_validate(user)
    assert payload.display_name == "Social User"
    assert payload.email_verified_at == now
    assert payload.auth_providers == ["github", "google"]
