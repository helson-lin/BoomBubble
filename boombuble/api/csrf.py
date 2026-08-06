"""Origin checks for cookie-authenticated state-changing requests."""

from __future__ import annotations

from fastapi import HTTPException, Request

from boombuble.config import get_settings

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def allowed_origins() -> set[str]:
    return {
        origin.strip().rstrip("/")
        for origin in get_settings().cors_origins.split(",")
        if origin.strip()
    }


async def require_csrf_origin(request: Request) -> None:
    """Allow same-origin/configured dashboard requests and reject other Origins."""

    if request.method.upper() in SAFE_METHODS:
        return
    origin = request.headers.get("origin")
    if not origin:
        return
    normalized = origin.strip().rstrip("/")
    same_origin = f"{request.url.scheme}://{request.url.netloc}".rstrip("/")
    if normalized == "null" or (
        normalized != same_origin and normalized not in allowed_origins()
    ):
        raise HTTPException(status_code=403, detail="cross-origin request blocked")
