"""FastAPI entrypoint."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from boombuble import __version__
from boombuble.api.routes_jobs import router as jobs_router
from boombuble.api.routes_media import router as media_router
from boombuble.api.routes_templates import router as templates_router
from boombuble.api.routes_uploads import router as uploads_router
from boombuble.config import get_settings
from boombuble.logging_setup import configure_logging, get_logger

log = get_logger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    configure_logging()
    settings = get_settings()
    log.info("api_start", env=settings.app_env, version=__version__)
    yield
    log.info("api_stop")


app = FastAPI(
    title="BoomBuble General Agent",
    version=__version__,
    description="通用 Agent 与受约束节点编排 API（商品视频为当前能力域）",
    lifespan=lifespan,
)

# Local dashboard (Vite default 5173) + common alt ports
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5180",
        "http://127.0.0.1:5180",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(jobs_router)
app.include_router(uploads_router)
app.include_router(media_router)
app.include_router(templates_router)


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


def run() -> None:
    import uvicorn

    settings = get_settings()
    uvicorn.run(
        "boombuble.api.main:app",
        host=settings.api_host,
        port=settings.api_port,
        reload=settings.app_env == "dev",
    )


if __name__ == "__main__":
    run()
