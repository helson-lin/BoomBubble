from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession

from boombuble.db.base import get_session
from boombuble.orchestrator.service import OrchestratorService


async def session_dep() -> AsyncGenerator[AsyncSession, None]:
    async for session in get_session():
        yield session


async def orchestrator_dep(
    session: AsyncSession,
) -> OrchestratorService:
    return OrchestratorService(session)
