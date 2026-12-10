"""Cookie-based authentication for the dashboard and API."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated

import httpx
import structlog
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from boombuble.api.authorization import audit
from boombuble.api.csrf import require_csrf_origin
from boombuble.api.deps import session_dep
from boombuble.config import get_settings
from boombuble.db.models import AuditLog, Project, User, UserSession
from boombuble.security import hash_password, normalize_email, verify_password

AUTH_COOKIE = "boombuble_session"
LOGIN_FAILURE_ACTION = "auth.login.failure"
TURNSTILE_VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
logger = structlog.get_logger(__name__)
router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _secure_cookie(request: Request | None = None) -> bool:
    settings = get_settings()
    if settings.auth_cookie_secure is not None:
        return settings.auth_cookie_secure
    if request is not None:
        forwarded_proto = (
            request.headers.get("x-forwarded-proto", "").split(",", 1)[0].strip().lower()
        )
        if forwarded_proto:
            return forwarded_proto == "https"
        return request.url.scheme == "https"
    return settings.production_mode


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=500)
    turnstile_token: str | None = Field(default=None, max_length=2048)


class UserOut(BaseModel):
    id: str
    username: str
    email: str | None = None
    display_name: str | None = None
    avatar_url: str | None = None
    email_verified: bool = False
    auth_providers: list[str] = Field(default_factory=list)
    role: str = "admin"


class AuthResponse(BaseModel):
    authenticated: bool = True
    user: UserOut


def _user_out(user: User) -> UserOut:
    return UserOut(
        id=str(user.id),
        username=user.username,
        email=user.email,
        display_name=user.display_name,
        avatar_url=user.avatar_url,
        email_verified=user.email_verified_at is not None,
        auth_providers=user.auth_providers,
        role=user.role,
    )


def _session_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _create_session_token() -> str:
    return secrets.token_urlsafe(48)


async def _verify_turnstile(token: str | None) -> None:
    secret = get_settings().turnstile_secret_key.strip()
    if not secret:
        return
    if not token:
        raise HTTPException(status_code=400, detail="请完成安全验证后再登录")
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            verification = await client.post(
                TURNSTILE_VERIFY_URL,
                data={"secret": secret, "response": token},
            )
            result = verification.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("turnstile_verification_unavailable", error=str(exc))
        raise HTTPException(
            status_code=503,
            detail="安全验证服务暂不可用，请稍后重试",
        ) from exc
    if verification.is_error or not bool(result.get("success")):
        logger.warning(
            "turnstile_verification_rejected",
            status_code=verification.status_code,
            error_codes=result.get("error-codes", []),
        )
        raise HTTPException(status_code=400, detail="安全验证失败，请重试")


async def _find_session(db: AsyncSession, token: str | None) -> UserSession | None:
    if not token:
        return None
    now = datetime.now(UTC)
    return await db.scalar(
        select(UserSession).where(
            UserSession.token_hash == _session_hash(token),
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
        )
    )


async def _find_user(session: AsyncSession, identifier: str) -> User | None:
    username_match = await session.scalar(select(User).where(User.username == identifier))
    if username_match is not None or "@" not in identifier:
        return username_match
    try:
        email = normalize_email(identifier)
    except ValueError:
        return None
    return await session.scalar(select(User).where(User.email == email))


async def _bootstrap_initial_admin(session: AsyncSession, body: LoginRequest) -> bool:
    """Create the first admin only when the configured bootstrap credentials match."""

    existing_id = await session.scalar(select(User.id).limit(1))
    if existing_id is not None:
        return False

    settings = get_settings()
    if not hmac.compare_digest(body.username, settings.auth_username) or not hmac.compare_digest(
        body.password, settings.auth_password
    ):
        return False

    user = User(
        username=settings.auth_username,
        password_hash=hash_password(settings.auth_password),
        role="admin",
        is_active=True,
    )
    session.add(user)
    try:
        await session.flush()
        await session.execute(
            update(Project)
            .where(Project.owner_user_id.is_(None))
            .values(owner_user_id=user.id)
        )
        await session.commit()
    except IntegrityError:
        # Two first requests may race. The unique username constraint makes the
        # winner authoritative; the loser can continue with the stored row.
        await session.rollback()
        return False
    return True


async def _login_rate_limited(
    db: AsyncSession, *, username: str, ip_address: str | None
) -> bool:
    since = datetime.now(UTC) - timedelta(seconds=get_settings().auth_login_window_sec)
    stmt = select(func.count(AuditLog.id)).where(
        AuditLog.action == LOGIN_FAILURE_ACTION,
        AuditLog.created_at >= since,
        AuditLog.ip_address == ip_address,
        AuditLog.detail["username"].as_string() == username,
    )
    count = await db.scalar(stmt)
    return int(count or 0) >= get_settings().auth_login_max_failures


async def current_user(
    db: Annotated[AsyncSession, Depends(session_dep)],
    session: Annotated[str | None, Cookie(alias=AUTH_COOKIE)] = None,
) -> UserOut:
    try:
        stored_session = await _find_session(db, session)
        if stored_session is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="请先登录",
                headers={"WWW-Authenticate": "Cookie"},
            )
        user = await db.get(User, stored_session.user_id)
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="认证服务暂不可用，请先完成数据库迁移",
        ) from exc
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="账号不存在或已停用",
            headers={"WWW-Authenticate": "Cookie"},
        )
    return _user_out(user)


def require_admin(user: Annotated[UserOut, Depends(current_user)]) -> UserOut:
    """Require the global administrator role for system-level settings."""

    if user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="仅管理员可操作")
    return user


@router.post(
    "/login",
    response_model=AuthResponse,
    summary="登录",
    description="从独立密码凭证校验账号，并通过 HttpOnly Cookie 建立 dashboard 会话。",
    responses={401: {"description": "账号或密码错误"}},
)
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(session_dep)],
    _: Annotated[None, Depends(require_csrf_origin)] = None,
) -> AuthResponse:
    ip_address = request.client.host if request.client else None
    await _verify_turnstile(body.turnstile_token)
    try:
        if await _login_rate_limited(
            db, username=body.username, ip_address=ip_address
        ):
            await audit(
                db,
                action="auth.login.rate_limited",
                detail={"username": body.username},
                ip_address=ip_address,
                user_agent=request.headers.get("user-agent"),
            )
            await db.commit()
            raise HTTPException(status_code=429, detail="登录失败次数过多，请稍后再试")
        user = await _find_user(db, body.username)
        if user is None:
            # The deployment credentials are only used to seed the first DB row.
            await _bootstrap_initial_admin(db, body)
            # Re-query after commit because the default session factory expires
            # ORM instances on commit.
            user = await _find_user(db, body.username)
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="认证服务暂不可用，请先完成数据库迁移",
        ) from exc

    password_hash = user.password_hash if user is not None else None
    if (
        user is None
        or not user.is_active
        or not password_hash
        or not verify_password(body.password, password_hash)
    ):
        await audit(
            db,
            action=LOGIN_FAILURE_ACTION,
            detail={"username": body.username},
            ip_address=ip_address,
            user_agent=request.headers.get("user-agent"),
        )
        await db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="账号或密码错误")
    now = datetime.now(UTC)
    user.last_login_at = now
    if user.password_credential is not None:
        user.password_credential.last_used_at = now
    token = _create_session_token()
    ttl = get_settings().auth_session_ttl_sec
    db.add(
        UserSession(
            user_id=user.id,
            token_hash=_session_hash(token),
            device_name=request.headers.get("user-agent", "")[:200] or None,
            ip_address=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
            expires_at=now + timedelta(seconds=ttl),
        )
    )
    await audit(
        db,
        action="auth.login.success",
        user=_user_out(user),
        resource_type="user",
        resource_id=user.id,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    # The default session factory expires ORM attributes on commit. Snapshot
    # the response fields before committing so this endpoint never performs an
    # implicit async refresh while serializing the response.
    user_out = _user_out(user)
    await db.commit()
    response.set_cookie(
        AUTH_COOKIE,
        token,
        max_age=ttl,
        httponly=True,
        samesite="lax",
        secure=_secure_cookie(request),
        path="/",
    )
    return AuthResponse(user=user_out)


@router.post(
    "/logout",
    status_code=204,
    summary="退出登录",
    description="清除当前 dashboard 会话 Cookie。",
)
async def logout(
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(session_dep)],
    session: Annotated[str | None, Cookie(alias=AUTH_COOKIE)] = None,
    _: Annotated[None, Depends(require_csrf_origin)] = None,
) -> None:
    if session:
        stored = await _find_session(db, session)
        if stored is not None:
            stored.revoked_at = datetime.now(UTC)
            await audit(
                db,
                action="auth.logout",
                user=stored.user_id,
                resource_type="session",
                resource_id=stored.id,
            )
            await db.commit()
    response.delete_cookie(
        AUTH_COOKIE,
        path="/",
        secure=_secure_cookie(request),
        httponly=True,
        samesite="lax",
    )


@router.get(
    "/me",
    response_model=AuthResponse,
    summary="读取当前登录用户",
    description="校验当前 HttpOnly Cookie 并返回当前用户。",
    responses={401: {"description": "未登录或会话已过期"}},
)
async def me(user: Annotated[UserOut, Depends(current_user)]) -> AuthResponse:
    return AuthResponse(user=user)
