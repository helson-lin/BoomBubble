"""Administrative APIs for users, roles, assets and projects."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from boombuble.api.auth import UserOut, require_admin
from boombuble.api.authorization import audit
from boombuble.api.deps import session_dep
from boombuble.db.models import Asset, Project, ProjectMember, User
from boombuble.security import hash_password

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])

AdminSession = Annotated[AsyncSession, Depends(session_dep)]
AdminUser = Annotated[UserOut, Depends(require_admin)]

USER_ROLES = {
    "admin": "管理员，可管理系统配置与全部资源",
    "user": "普通用户，可使用创作功能与本人/被授权项目",
}
class PageInfo(BaseModel):
    page: int
    page_size: int
    total: int


class UserItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    username: str
    role: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


class UserPage(BaseModel):
    items: list[UserItem]
    pagination: PageInfo


class UserCreateRequest(BaseModel):
    username: str = Field(min_length=1, max_length=120, pattern=r"^[^\s]+$")
    password: str = Field(min_length=12, max_length=500)
    role: Literal["admin", "user"] = "user"
    is_active: bool = True


class UserUpdateRequest(BaseModel):
    password: str | None = Field(default=None, min_length=12, max_length=500)
    role: Literal["admin", "user"] | None = None
    is_active: bool | None = None


class RoleItem(BaseModel):
    name: str
    label: str
    description: str
    user_count: int


class AssetItem(BaseModel):
    id: uuid.UUID
    owner_user_id: uuid.UUID | None
    owner_username: str | None
    project_id: uuid.UUID | None
    project_name: str | None
    source: str
    kind: str
    name: str
    original_filename: str | None
    mime_type: str | None
    size_bytes: int
    storage_backend: str
    preview_url: str
    poster_url: str | None
    deleted_at: datetime | None
    created_at: datetime


class AssetPage(BaseModel):
    items: list[AssetItem]
    pagination: PageInfo


class AssetUpdateRequest(BaseModel):
    deleted: bool | None = None
    project_id: uuid.UUID | None = None


def _asset_preview_url(uri: str) -> str:
    return f"/api/v1/media?uri={quote(uri, safe='')}"


def _asset_poster_url(asset: Asset) -> str | None:
    if asset.kind != "video" and not (asset.mime_type or "").startswith("video/"):
        return None
    return f"/api/v1/media/poster?uri={quote(asset.uri, safe='')}"


class ProjectItem(BaseModel):
    id: uuid.UUID
    name: str
    status: str
    owner_user_id: uuid.UUID | None
    owner_username: str | None
    member_count: int
    created_at: datetime
    updated_at: datetime


class ProjectPage(BaseModel):
    items: list[ProjectItem]
    pagination: PageInfo


class ProjectUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    status: Literal["active", "archived", "suspended"] | None = None
    owner_user_id: uuid.UUID | None = None


def _page(page: int, page_size: int) -> tuple[int, int]:
    return (page - 1) * page_size, page_size


async def _count(session: AsyncSession, stmt) -> int:
    return int(await session.scalar(stmt) or 0)


async def _audit_request(
    session: AsyncSession,
    request: Request,
    *,
    action: str,
    user: UserOut,
    resource_type: str,
    resource_id: uuid.UUID | None = None,
    detail: dict | None = None,
) -> None:
    await audit(
        session,
        action=action,
        user=user,
        resource_type=resource_type,
        resource_id=resource_id,
        detail=detail,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )


@router.get("/users", response_model=UserPage, summary="分页查询用户")
async def list_users(
    session: AdminSession,
    _: AdminUser,
    q: str | None = Query(default=None, max_length=120),
    role: Literal["admin", "user"] | None = None,
    is_active: bool | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> UserPage:
    filters = []
    if q:
        filters.append(User.username.ilike(f"%{q.strip()}%"))
    if role:
        filters.append(User.role == role)
    if is_active is not None:
        filters.append(User.is_active == is_active)
    total = await _count(session, select(func.count(User.id)).where(*filters))
    offset, limit = _page(page, page_size)
    rows = list(
        (
            await session.execute(
                select(User).where(*filters).order_by(User.created_at.desc()).offset(offset).limit(limit)
            )
        )
        .scalars()
        .all()
    )
    return UserPage(
        items=[UserItem.model_validate(row) for row in rows],
        pagination=PageInfo(page=page, page_size=page_size, total=total),
    )


@router.post(
    "/users", response_model=UserItem, status_code=status.HTTP_201_CREATED, summary="创建用户"
)
async def create_user(
    body: UserCreateRequest,
    request: Request,
    session: AdminSession,
    admin: AdminUser,
) -> UserItem:
    user = User(
        username=body.username,
        password_hash=hash_password(body.password),
        role=body.role,
        is_active=body.is_active,
    )
    session.add(user)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="用户名已存在") from exc
    await _audit_request(
        session,
        request,
        action="admin.user.create",
        user=admin,
        resource_type="user",
        resource_id=user.id,
        detail={"username": user.username, "role": user.role, "is_active": user.is_active},
    )
    response = UserItem.model_validate(user)
    await session.commit()
    return response


@router.patch("/users/{user_id}", response_model=UserItem, summary="更新用户")
async def update_user(
    user_id: uuid.UUID,
    body: UserUpdateRequest,
    request: Request,
    session: AdminSession,
    admin: AdminUser,
) -> UserItem:
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="用户不存在")
    if user.id == uuid.UUID(admin.id) and body.is_active is False:
        raise HTTPException(status_code=400, detail="不能停用当前登录管理员")
    if user.id == uuid.UUID(admin.id) and body.role == "user":
        raise HTTPException(status_code=400, detail="不能降级当前登录管理员")
    removes_admin_access = (body.role == "user" and user.role == "admin") or (
        body.is_active is False and user.role == "admin" and user.is_active
    )
    if removes_admin_access:
        active_admins = await _count(
            session,
            select(func.count(User.id)).where(User.role == "admin", User.is_active.is_(True)),
        )
        if active_admins <= 1:
            raise HTTPException(status_code=400, detail="系统至少需要保留一个启用中的管理员")
    if body.password is not None:
        user.password_hash = hash_password(body.password)
    if body.role is not None:
        user.role = body.role
    if body.is_active is not None:
        user.is_active = body.is_active
    await _audit_request(
        session,
        request,
        action="admin.user.update",
        user=admin,
        resource_type="user",
        resource_id=user.id,
        detail={
            "role": body.role,
            "is_active": body.is_active,
            "password_changed": body.password is not None,
        },
    )
    response = UserItem.model_validate(user)
    await session.commit()
    return response


@router.get("/roles", response_model=list[RoleItem], summary="查询角色目录")
async def list_roles(session: AdminSession, _: AdminUser) -> list[RoleItem]:
    counts = dict(
        (
            await session.execute(select(User.role, func.count(User.id)).group_by(User.role))
        ).all()
    )
    return [
        RoleItem(
            name=name,
            label="管理员" if name == "admin" else "普通用户",
            description=description,
            user_count=int(counts.get(name, 0)),
        )
        for name, description in USER_ROLES.items()
    ]


@router.get("/assets", response_model=AssetPage, summary="分页查询素材")
async def list_assets(
    session: AdminSession,
    _: AdminUser,
    q: str | None = Query(default=None, max_length=200),
    kind: str | None = Query(default=None, max_length=40),
    owner_user_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    include_deleted: bool = False,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> AssetPage:
    filters = []
    if q:
        term = f"%{q.strip()}%"
        filters.append(or_(Asset.name.ilike(term), Asset.original_filename.ilike(term)))
    if kind:
        filters.append(Asset.kind == kind)
    if owner_user_id:
        filters.append(Asset.owner_user_id == owner_user_id)
    if project_id:
        filters.append(Asset.project_id == project_id)
    if not include_deleted:
        filters.append(Asset.deleted_at.is_(None))
    total = await _count(session, select(func.count(Asset.id)).where(*filters))
    offset, limit = _page(page, page_size)
    rows = (
        await session.execute(
            select(Asset, User.username, Project.name)
            .outerjoin(User, User.id == Asset.owner_user_id)
            .outerjoin(Project, Project.id == Asset.project_id)
            .where(*filters)
            .order_by(Asset.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
    ).all()
    return AssetPage(
        items=[
            AssetItem(
                id=asset.id,
                owner_user_id=asset.owner_user_id,
                owner_username=owner_username,
                project_id=asset.project_id,
                project_name=project_name,
                source=asset.source,
                kind=asset.kind,
                name=asset.name,
                original_filename=asset.original_filename,
                mime_type=asset.mime_type,
                size_bytes=asset.size_bytes,
                storage_backend=asset.storage_backend,
                preview_url=_asset_preview_url(asset.uri),
                poster_url=_asset_poster_url(asset),
                deleted_at=asset.deleted_at,
                created_at=asset.created_at,
            )
            for asset, owner_username, project_name in rows
        ],
        pagination=PageInfo(page=page, page_size=page_size, total=total),
    )


@router.patch("/assets/{asset_id}", response_model=AssetItem, summary="更新素材状态")
async def update_asset(
    asset_id: uuid.UUID,
    body: AssetUpdateRequest,
    request: Request,
    session: AdminSession,
    admin: AdminUser,
) -> AssetItem:
    asset = await session.get(Asset, asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail="素材不存在")
    if body.project_id is not None and await session.get(Project, body.project_id) is None:
        raise HTTPException(status_code=400, detail="目标项目不存在")
    if body.deleted is not None:
        asset.deleted_at = None if not body.deleted else (asset.deleted_at or datetime.now(UTC))
    if body.project_id is not None:
        asset.project_id = body.project_id
    await _audit_request(
        session,
        request,
        action="admin.asset.update",
        user=admin,
        resource_type="asset",
        resource_id=asset.id,
        detail={
            "deleted": body.deleted,
            "project_id": str(body.project_id) if body.project_id else None,
        },
    )
    owner_username = await session.scalar(
        select(User.username).where(User.id == asset.owner_user_id)
    )
    project_name = await session.scalar(select(Project.name).where(Project.id == asset.project_id))
    response = AssetItem(
        id=asset.id,
        owner_user_id=asset.owner_user_id,
        owner_username=owner_username,
        project_id=asset.project_id,
        project_name=project_name,
        source=asset.source,
        kind=asset.kind,
        name=asset.name,
        original_filename=asset.original_filename,
        mime_type=asset.mime_type,
        size_bytes=asset.size_bytes,
        storage_backend=asset.storage_backend,
        preview_url=_asset_preview_url(asset.uri),
        poster_url=_asset_poster_url(asset),
        deleted_at=asset.deleted_at,
        created_at=asset.created_at,
    )
    await session.commit()
    return response


@router.get("/projects", response_model=ProjectPage, summary="分页查询项目")
async def list_projects(
    session: AdminSession,
    _: AdminUser,
    q: str | None = Query(default=None, max_length=200),
    owner_user_id: uuid.UUID | None = None,
    project_status: Literal["active", "archived", "suspended"] | None = Query(
        default=None, alias="status"
    ),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> ProjectPage:
    filters = []
    if q:
        filters.append(Project.name.ilike(f"%{q.strip()}%"))
    if owner_user_id:
        filters.append(Project.owner_user_id == owner_user_id)
    if project_status:
        filters.append(Project.status == project_status)
    total = await _count(session, select(func.count(Project.id)).where(*filters))
    member_count = (
        select(func.count(ProjectMember.user_id))
        .where(ProjectMember.project_id == Project.id)
        .correlate(Project)
        .scalar_subquery()
    )
    offset, limit = _page(page, page_size)
    rows = (
        await session.execute(
            select(Project, User.username, member_count)
            .outerjoin(User, User.id == Project.owner_user_id)
            .where(*filters)
            .order_by(Project.updated_at.desc())
            .offset(offset)
            .limit(limit)
        )
    ).all()
    return ProjectPage(
        items=[
            ProjectItem(
                id=project.id,
                name=project.name,
                status=project.status,
                owner_user_id=project.owner_user_id,
                owner_username=owner_username,
                member_count=int(count or 0),
                created_at=project.created_at,
                updated_at=project.updated_at,
            )
            for project, owner_username, count in rows
        ],
        pagination=PageInfo(page=page, page_size=page_size, total=total),
    )


@router.patch("/projects/{project_id}", response_model=ProjectItem, summary="更新项目")
async def update_project(
    project_id: uuid.UUID,
    body: ProjectUpdateRequest,
    request: Request,
    session: AdminSession,
    admin: AdminUser,
) -> ProjectItem:
    project = await session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="项目不存在")
    if body.owner_user_id is not None and await session.get(User, body.owner_user_id) is None:
        raise HTTPException(status_code=400, detail="目标用户不存在")
    if body.name is not None:
        project.name = body.name.strip()
    if body.status is not None:
        project.status = body.status
    if body.owner_user_id is not None:
        project.owner_user_id = body.owner_user_id
    await _audit_request(
        session,
        request,
        action="admin.project.update",
        user=admin,
        resource_type="project",
        resource_id=project.id,
        detail={
            "status": body.status,
            "owner_user_id": str(body.owner_user_id) if body.owner_user_id else None,
        },
    )
    owner_username = await session.scalar(
        select(User.username).where(User.id == project.owner_user_id)
    )
    member_count = await _count(
        session,
        select(func.count(ProjectMember.user_id)).where(ProjectMember.project_id == project.id),
    )
    response = ProjectItem(
        id=project.id,
        name=project.name,
        status=project.status,
        owner_user_id=project.owner_user_id,
        owner_username=owner_username,
        member_count=member_count,
        created_at=project.created_at,
        updated_at=project.updated_at,
    )
    await session.commit()
    return response
