"""FastAPI entrypoint."""

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from boombuble import __version__
from boombuble.api.auth import current_user
from boombuble.api.auth import router as auth_router
from boombuble.api.csrf import require_csrf_origin
from boombuble.api.openapi import configure_openapi_routes
from boombuble.api.routes_admin import router as admin_router
from boombuble.api.routes_jobs import router as jobs_router
from boombuble.api.routes_media import router as media_router
from boombuble.api.routes_provider_configs import router as provider_configs_router
from boombuble.api.routes_skills import router as skills_router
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
    title="BoomBubble API",
    summary="通用 AI 图片与视频创作平台 API",
    version=__version__,
    description="""
BoomBubble 是一个通用 AI 图片与视频创作平台。

## API 能力

- **video-jobs**：项目、Agent 对话、自由画布节点、连线、任务和产物
- **catalog**：模型目录、模板和模板参数填充
- **uploads**：图片上传和统一素材库
- **media**：媒体预览和存储 URI 代理
- **skills**：用户私有 Creative Skill 草稿、校验和不可变版本
- **system**：健康检查

所有接口的请求体和响应体都会从 Pydantic 模型自动生成 OpenAPI Schema。
生成媒体通常是同步返回当前节点产物；Agent 流式接口使用 `text/event-stream`，
事件类型包括 `trace`、`tool.call`、`tool.result`、`message.delta`、`question` 和 `done`。
""",
    contact={"name": "BoomBubble API Team"},
    license_info={"name": "Internal API"},
    openapi_tags=[
        {
            "name": "video-jobs",
            "description": "项目生命周期、Agent 会话、自由画布节点和产物。",
        },
        {
            "name": "catalog",
            "description": "模型目录、UGC 模板和模板应用。",
        },
        {
            "name": "uploads",
            "description": "上传图片并读取统一素材库。",
        },
        {
            "name": "media",
            "description": "读取生成产物和存储媒体 URI。",
        },
        {
            "name": "skills",
            "description": "管理当前用户私有的声明式 Creative Skill。",
        },
        {
            "name": "system",
            "description": "服务运行状态和版本信息。",
        },
        {
            "name": "auth",
            "description": "登录会话和当前用户身份。",
        },
        {
            "name": "admin",
            "description": "管理员专用的用户、角色、素材、项目和系统渠道管理。",
        },
    ],
    lifespan=lifespan,
)

settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=[item.strip() for item in settings.cors_origins.split(",") if item.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
auth_dependency = [Depends(current_user), Depends(require_csrf_origin)]
app.include_router(jobs_router, dependencies=auth_dependency)
app.include_router(uploads_router, dependencies=auth_dependency)
app.include_router(media_router, dependencies=auth_dependency)
app.include_router(templates_router, dependencies=auth_dependency)
app.include_router(skills_router, dependencies=auth_dependency)
app.include_router(
    provider_configs_router,
    dependencies=[Depends(current_user), Depends(require_csrf_origin)],
)
app.include_router(
    admin_router,
    dependencies=[Depends(current_user), Depends(require_csrf_origin)],
)
app.include_router(auth_router)


@app.get(
    "/healthz",
    tags=["system"],
    summary="检查服务健康状态",
    description="返回 API 服务是否可用以及当前 BoomBubble 版本。",
    responses={200: {"description": "服务正常"}},
)
async def healthz() -> dict[str, object]:
    return {
        "status": "ok",
        "version": __version__,
    }


# Routers must be mounted before applying the centralized operation metadata.
configure_openapi_routes(app)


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
