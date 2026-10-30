"""Permission-management regression tests for accounts and project members."""

from __future__ import annotations

import importlib.util
import uuid
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest
import sqlalchemy as sa
from fastapi import HTTPException, Request
from sqlalchemy.exc import IntegrityError

from boombuble.api import routes_uploads
from boombuble.api.auth import UserOut
from boombuble.api.routes_admin import (
    ProjectMemberCreateRequest,
    UserCreateRequest,
    UserUpdateRequest,
    add_project_member,
    create_user,
    list_project_members,
    list_roles,
    remove_project_member,
    update_user,
)
from boombuble.db.models import AuditLog, Project, ProjectMember, User
from boombuble.security import hash_password, normalize_email, verify_password

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "alembic" / "versions" / "019_account_permissions.py"


class _OperationsRecorder:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []

    def __getattr__(self, name: str):
        def record(*args: Any, **kwargs: Any) -> None:
            self.calls.append((name, args, kwargs))

        return record


def _load_migration():
    spec = importlib.util.spec_from_file_location("account_permissions_019", MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _request() -> Request:
    return Request(
        {
            "type": "http",
            "method": "PATCH",
            "path": "/",
            "headers": [],
            "client": ("127.0.0.1", 1),
            "scheme": "http",
            "server": ("testserver", 80),
        }
    )


def _user(*, role: str = "user", email: str = "user@example.com") -> User:
    now = datetime.now(UTC)
    return User(
        id=uuid.uuid4(),
        username=f"user-{uuid.uuid4().hex[:8]}",
        email=email,
        password_hash=hash_password("original-password"),
        role=role,
        is_active=True,
        created_at=now,
        updated_at=now,
    )


def test_email_is_normalized_and_validated_at_account_boundary():
    body = UserCreateRequest(
        username="creator",
        email=" Creator@Example.COM ",
        password="a-secure-password",
    )
    assert body.email == "creator@example.com"
    assert normalize_email("ADMIN@EXAMPLE.COM") == "admin@example.com"
    with pytest.raises(ValueError):
        normalize_email("not-an-email")


def test_migration_adds_email_and_permission_constraints(monkeypatch):
    migration = _load_migration()
    recorder = _OperationsRecorder()
    monkeypatch.setattr(migration, "op", recorder)

    migration.upgrade()

    assert any(
        call[0] == "add_column" and call[1][0] == "users" and call[1][1].name == "email"
        for call in recorder.calls
    )
    constraint_names = {
        call[1][0] for call in recorder.calls if call[0] == "create_check_constraint"
    }
    assert constraint_names == {
        "ck_users_email_normalized",
        "ck_users_role",
        "ck_project_members_role",
        "ck_project_members_status",
    }
    assert (
        "create_unique_constraint",
        ("uq_users_email", "users", ["email"]),
        {},
    ) in recorder.calls


def test_models_constrain_global_and_project_roles():
    user_constraints = {
        constraint.name
        for constraint in User.__table__.constraints
        if isinstance(constraint, sa.CheckConstraint)
    }
    member_constraints = {
        constraint.name
        for constraint in ProjectMember.__table__.constraints
        if isinstance(constraint, sa.CheckConstraint)
    }
    assert {"ck_users_email_normalized", "ck_users_role"}.issubset(user_constraints)
    assert {"ck_project_members_role", "ck_project_members_status"}.issubset(
        member_constraints
    )


class _CreateAccountSession:
    def __init__(self) -> None:
        self.added: list[Any] = []
        self.committed = False
        self.refreshed_attributes: list[str] | None = None

    def add(self, row: Any) -> None:
        self.added.append(row)

    async def flush(self) -> None:
        user = next(row for row in self.added if isinstance(row, User))
        now = datetime.now(UTC)
        user.id = uuid.uuid4()
        user.created_at = now
        user.updated_at = now

    async def refresh(self, user: User, *, attribute_names: list[str]) -> None:
        self.refreshed_attributes = attribute_names
        # Simulate the relationship state produced by an async SQLAlchemy refresh.
        user.password_credential = user.password_credential
        user.identities = list(user.identities)

    async def rollback(self) -> None:
        raise AssertionError("valid user creation must not roll back")

    async def commit(self) -> None:
        self.committed = True


async def test_create_user_loads_auth_relationships_before_serialization():
    session = _CreateAccountSession()
    response = await create_user(
        UserCreateRequest(
            username="created-user",
            email="created@example.com",
            password="a-secure-password",
        ),
        _request(),
        session,
        UserOut(id=str(uuid.uuid4()), username="admin", role="admin"),
    )

    assert response.username == "created-user"
    assert response.auth_providers == ["password"]
    assert session.refreshed_attributes == ["password_credential", "identities"]
    assert session.committed is True


class _AccountSession:
    def __init__(self, user: User):
        self.user = user
        self.added: list[Any] = []
        self.executed: list[Any] = []
        self.committed = False
        self.refreshed = False
        self.rolled_back = False

    async def get(self, model, key):
        if model is User and key == self.user.id:
            return self.user
        return None

    async def flush(self) -> None:
        self.user.__dict__.pop("updated_at", None)

    async def refresh(self, user: User) -> None:
        user.updated_at = datetime.now(UTC)
        self.refreshed = True

    async def rollback(self) -> None:
        self.rolled_back = True

    async def execute(self, statement):
        self.executed.append(statement)
        return None

    def add(self, row) -> None:
        self.added.append(row)

    async def commit(self) -> None:
        self.committed = True


async def test_password_reset_revokes_existing_sessions():
    target = _user()
    session = _AccountSession(target)
    admin = UserOut(id=str(uuid.uuid4()), username="admin", role="admin")

    result = await update_user(
        target.id,
        UserUpdateRequest(password="replacement-password"),
        _request(),
        session,
        admin,
    )

    assert result.id == target.id
    assert verify_password("replacement-password", target.password_hash)
    assert any("UPDATE user_sessions" in str(statement) for statement in session.executed)
    audit_log = next(row for row in session.added if isinstance(row, AuditLog))
    assert audit_log.detail["sessions_revoked"] is True
    assert session.refreshed is True
    assert session.committed is True


async def test_duplicate_email_returns_conflict_without_serializing_expired_user():
    target = _user()

    class _DuplicateEmailSession(_AccountSession):
        async def flush(self) -> None:
            raise IntegrityError("duplicate email", {}, Exception("unique violation"))

    session = _DuplicateEmailSession(target)
    with pytest.raises(HTTPException) as caught:
        await update_user(
            target.id,
            UserUpdateRequest(email="taken@example.com"),
            _request(),
            session,
            UserOut(id=str(uuid.uuid4()), username="admin", role="admin"),
        )

    assert caught.value.status_code == 409
    assert session.rolled_back is True
    assert session.refreshed is False


class _MemberSession:
    def __init__(self, project: Project, user: User):
        self.project = project
        self.user = user
        self.membership: ProjectMember | None = None
        self.added: list[Any] = []
        self.committed = False

    async def get(self, model, key):
        if model is Project and key == self.project.id:
            return self.project
        if model is User and key == self.user.id:
            return self.user
        if model is ProjectMember and key == (self.project.id, self.user.id):
            return self.membership
        return None

    async def scalar(self, _statement):
        return self.user

    def add(self, row) -> None:
        self.added.append(row)
        if isinstance(row, ProjectMember):
            self.membership = row

    async def commit(self) -> None:
        self.committed = True


async def test_admin_can_add_and_revoke_project_member():
    owner = _user(email="owner@example.com")
    member = _user(email="member@example.com")
    project = Project(
        id=uuid.uuid4(),
        owner_user_id=owner.id,
        name="Permission project",
        status="active",
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    session = _MemberSession(project, member)
    admin = UserOut(id=str(uuid.uuid4()), username="admin", role="admin")

    result = await add_project_member(
        project.id,
        ProjectMemberCreateRequest(user_id=member.id, role="viewer"),
        _request(),
        session,
        admin,
    )
    assert result.role == "viewer"
    assert session.membership is not None and session.membership.status == "active"

    await remove_project_member(
        project.id,
        member.id,
        _request(),
        session,
        admin,
    )
    assert session.membership.status == "revoked"


async def test_project_member_list_uses_unambiguous_user_join():
    owner = _user(email="owner@example.com")
    project = Project(
        id=uuid.uuid4(),
        owner_user_id=owner.id,
        name="Member list project",
        status="active",
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )

    class _EmptyRows:
        def all(self):
            return []

    class _MemberListSession:
        count_sql = ""

        async def get(self, model, key):
            return project if model is Project and key == project.id else None

        async def scalar(self, statement):
            self.count_sql = str(statement)
            return 0

        async def execute(self, _statement):
            return _EmptyRows()

    session = _MemberListSession()
    result = await list_project_members(
        project.id,
        session,
        UserOut(id=str(uuid.uuid4()), username="admin", role="admin"),
        q=None,
        page=1,
        page_size=10,
    )

    assert result.pagination.total == 0
    assert "JOIN users ON users.id = project_members.user_id" in session.count_sql


async def test_project_owner_cannot_be_removed_as_member():
    owner = _user(email="owner@example.com")
    project = Project(
        id=uuid.uuid4(),
        owner_user_id=owner.id,
        name="Protected owner",
        status="active",
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    session = _MemberSession(project, owner)
    session.membership = ProjectMember(
        project_id=project.id,
        user_id=owner.id,
        role="owner",
        status="active",
    )

    with pytest.raises(HTTPException) as caught:
        await remove_project_member(
            project.id,
            owner.id,
            _request(),
            session,
            UserOut(id=str(uuid.uuid4()), username="admin", role="admin"),
        )

    assert caught.value.status_code == 400
    assert session.membership.status == "active"


async def test_project_asset_owner_still_requires_current_project_write_access(monkeypatch):
    user_id = uuid.uuid4()
    asset = SimpleNamespace(
        id=uuid.uuid4(),
        owner_user_id=user_id,
        project_id=uuid.uuid4(),
        deleted_at=None,
    )
    session = SimpleNamespace(get=AsyncMock(return_value=asset))
    authorize = AsyncMock(side_effect=HTTPException(status_code=404, detail="project not found"))
    monkeypatch.setattr(routes_uploads, "ensure_project_access", authorize)

    with pytest.raises(HTTPException) as caught:
        await routes_uploads.delete_asset(
            str(asset.id),
            session,
            UserOut(id=str(user_id), username="former-owner", role="user"),
        )

    assert caught.value.status_code == 404
    assert authorize.await_args.kwargs["write"] is True
    assert asset.deleted_at is None


async def test_project_role_counts_distinct_users_instead_of_memberships():
    class _Rows:
        def __init__(self, rows):
            self.rows = rows

        def all(self):
            return self.rows

    class _RoleSession:
        def __init__(self):
            self.statements = []

        async def execute(self, statement):
            self.statements.append(statement)
            if len(self.statements) == 1:
                return _Rows([("admin", 1), ("user", 1)])
            return _Rows([("owner", 2)])

    session = _RoleSession()
    roles = await list_roles(
        session,
        UserOut(id=str(uuid.uuid4()), username="admin", role="admin"),
    )

    owner = next(role for role in roles if role.scope == "project" and role.name == "owner")
    assert owner.user_count == 2
    assert "count(distinct(project_members.user_id))" in str(session.statements[1]).lower()
