"""Central OpenAPI metadata for every public BoomBubble endpoint."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from fastapi.routing import APIRoute

# (HTTP method, route path) -> stable operation metadata. Keeping this in one
# table makes Swagger coverage auditable when a new endpoint is added.
OPERATIONS: dict[tuple[str, str], dict[str, Any]] = {
    ("GET", "/healthz"): {
        "operation_id": "getHealth",
        "summary": "检查服务健康状态",
        "description": "返回 API 服务状态和当前 BoomBubble 版本。",
    },
    ("POST", "/api/v1/auth/login"): {
        "operation_id": "login",
        "summary": "登录",
        "description": "校验管理员账号并建立 HttpOnly Cookie 会话。",
        "responses": {401: {"description": "账号或密码错误"}},
    },
    ("POST", "/api/v1/auth/logout"): {
        "operation_id": "logout",
        "summary": "退出登录",
        "description": "清除当前 dashboard 会话 Cookie。",
    },
    ("GET", "/api/v1/auth/me"): {
        "operation_id": "getCurrentUser",
        "summary": "读取当前登录用户",
        "description": "校验当前会话并返回当前用户。",
        "responses": {401: {"description": "未登录或会话已过期"}},
    },
    ("GET", "/api/v1/video-jobs"): {
        "operation_id": "listProjects",
        "summary": "列出项目",
        "description": "分页返回项目卡片、封面、状态和更新时间。",
    },
    ("GET", "/api/v1/skills"): {
        "operation_id": "listCreativeSkills",
        "summary": "列出我的 Creative Skill",
        "description": "分页返回当前登录用户未删除的私有 Skill 草稿和发布状态。",
    },
    ("POST", "/api/v1/skills"): {
        "operation_id": "createCreativeSkill",
        "summary": "创建 Creative Skill 草稿",
        "description": "创建经过严格声明校验的私有草稿，不产生已发布版本或执行任务。",
    },
    ("GET", "/api/v1/skills/{skill_id}"): {
        "operation_id": "getCreativeSkill",
        "summary": "读取 Creative Skill",
        "description": "读取当前用户拥有的 Skill 草稿和不可变发布版本。",
    },
    ("PATCH", "/api/v1/skills/{skill_id}"): {
        "operation_id": "updateCreativeSkillDraft",
        "summary": "更新 Creative Skill 草稿",
        "description": "按 draft revision 替换可编辑草稿，不修改任何已发布版本。",
    },
    ("POST", "/api/v1/skills/{skill_id}/validate"): {
        "operation_id": "validateCreativeSkill",
        "summary": "校验 Creative Skill",
        "description": "执行零模型、零媒体任务的确定性校验并返回上下文预览。",
    },
    ("POST", "/api/v1/skills/{skill_id}/publish"): {
        "operation_id": "publishCreativeSkill",
        "summary": "发布 Creative Skill 版本",
        "description": "锁定草稿并原子创建一个新的不可变版本。",
    },
    ("POST", "/api/v1/skills/{skill_id}/duplicate"): {
        "operation_id": "duplicateCreativeSkill",
        "summary": "复制 Creative Skill",
        "description": "把当前用户拥有的 Skill 草稿复制为独立私有草稿并重新校验素材。",
    },
    ("POST", "/api/v1/skills/{skill_id}/disable"): {
        "operation_id": "disableCreativeSkill",
        "summary": "禁用 Creative Skill",
        "description": "禁止 Skill 进入后续使用，同时保留草稿和历史发布版本。",
    },
    ("DELETE", "/api/v1/skills/{skill_id}"): {
        "operation_id": "deleteCreativeSkill",
        "summary": "删除 Creative Skill",
        "description": "软删除 Skill；历史版本、画布、任务、素材和产物不受影响。",
    },
    ("POST", "/api/v1/video-jobs"): {
        "operation_id": "createProject",
        "summary": "创建图片或视频项目",
        "description": "创建 Agent、自由画布或传统 Pipeline 项目。",
    },
    ("POST", "/api/v1/video-jobs/{job_id}/agent-stream"): {
        "operation_id": "streamAgentMessage",
        "summary": "流式运行 Agent",
        "description": (
            "运行一轮 ReAct Agent，通过 SSE 返回观察、决策、工具调用、"
            "增量回复、追问和结束事件。"
        ),
        "responses": {
            200: {
                "description": "Agent SSE 事件流",
                "content": {
                    "text/event-stream": {
                        "example": 'data: {"type":"message.delta","delta":"正在处理"}\n\n'
                    }
                },
            }
        },
    },
    ("GET", "/api/v1/video-jobs/{job_id}/agent-sessions"): {
        "operation_id": "listAgentSessions",
        "summary": "列出 Agent 会话",
        "description": "按最近更新时间返回当前项目的全部 Agent 会话摘要。",
    },
    ("POST", "/api/v1/video-jobs/{job_id}/agent-sessions"): {
        "operation_id": "createAgentSession",
        "summary": "新建 Agent 会话",
        "description": "在当前项目中新建一个独立的 Agent 会话。",
    },
    ("GET", "/api/v1/video-jobs/{job_id}/agent-sessions/{session_id}"): {
        "operation_id": "getAgentSession",
        "summary": "读取 Agent 会话",
        "description": "返回一个 Agent 会话及其按顺序持久化的全部消息。",
    },
    ("PUT", "/api/v1/video-jobs/{job_id}/agent-sessions/{session_id}/skill"): {
        "operation_id": "bindAgentSessionSkill",
        "summary": "绑定会话 Creative Skill",
        "description": "把当前用户私有 Skill 的当前发布版本固定绑定到指定 Agent 会话。",
    },
    ("DELETE", "/api/v1/video-jobs/{job_id}/agent-sessions/{session_id}/skill"): {
        "operation_id": "unbindAgentSessionSkill",
        "summary": "移除会话 Creative Skill",
        "description": "移除下一轮使用的 Skill，不修改任何历史 AgentRun 快照。",
    },
    ("POST", "/api/v1/video-jobs/{job_id}/free-nodes/run"): {
        "operation_id": "runCanvasNode",
        "summary": "执行自由画布节点",
        "description": (
            "执行文本、生图、生视频或 TTS 节点。支持参考图、镜头控制、"
            "多候选抽卡和强制重跑。"
        ),
    },
    ("PUT", "/api/v1/video-jobs/{job_id}/free-graph"): {
        "operation_id": "replaceCanvasGraph",
        "summary": "保存完整画布",
        "description": "保存节点、连线、布局、候选结果和项目统一画风。",
    },
    ("GET", "/api/v1/video-jobs/{job_id}/free-graph"): {
        "operation_id": "getCanvasGraph",
        "summary": "读取画布",
        "description": "返回项目当前全部自由画布节点、连线和统一画风。",
    },
    ("POST", "/api/v1/video-jobs/{job_id}/free-graph/nodes"): {
        "operation_id": "createCanvasNode",
        "summary": "创建画布节点",
        "description": "创建文本、生图、生视频或 TTS 节点，并返回权威节点 ID。",
    },
    ("PUT", "/api/v1/video-jobs/{job_id}/free-graph/nodes/{node_id}"): {
        "operation_id": "updateCanvasNode",
        "summary": "更新画布节点",
        "description": "合并更新节点配置、状态、候选结果或主候选。",
    },
    ("DELETE", "/api/v1/video-jobs/{job_id}/free-graph/nodes/{node_id}"): {
        "operation_id": "deleteCanvasNode",
        "summary": "删除画布节点",
        "description": "删除节点以及与该节点关联的所有连线。",
    },
    ("POST", "/api/v1/video-jobs/{job_id}/free-graph/edges"): {
        "operation_id": "createCanvasEdge",
        "summary": "连接画布节点",
        "description": (
            "创建一条上游到下游的有向连线；服务端会校验并补齐 fromPort/toPort，"
            "兼容旧版仅提交 from/to 的连线。"
        ),
    },
    ("DELETE", "/api/v1/video-jobs/{job_id}/free-graph/edges/{edge_id}"): {
        "operation_id": "deleteCanvasEdge",
        "summary": "删除画布连线",
        "description": "按连线 ID 删除一条画布连接。",
    },
    ("PATCH", "/api/v1/video-jobs/{job_id}"): {
        "operation_id": "renameProject",
        "summary": "重命名项目",
        "description": "更新项目名称并返回完整项目状态。",
    },
    ("GET", "/api/v1/video-jobs/{job_id}"): {
        "operation_id": "getProject",
        "summary": "读取项目状态",
        "description": "返回项目、任务、Agent 元数据和当前版本状态。",
    },
    ("GET", "/api/v1/video-jobs/{job_id}/artifacts"): {
        "operation_id": "listProjectArtifacts",
        "summary": "列出项目产物",
        "description": "返回项目所有图片、视频、音频、文本和中间产物。",
    },
    ("POST", "/api/v1/video-jobs/{job_id}/rerun"): {
        "operation_id": "rerunProject",
        "summary": "从指定阶段重跑项目",
        "description": "创建新版本，并从脚本、生图、生视频、配音或 QA 阶段重新执行。",
    },
    ("GET", "/api/v1/assets"): {
        "operation_id": "listAssets",
        "summary": "列出素材库",
        "description": "合并返回上传素材和所有项目生成的图片、视频。",
    },
    ("POST", "/api/v1/uploads/images"): {
        "operation_id": "uploadImages",
        "summary": "上传参考图片",
        "description": "上传 JPEG、PNG 或 WebP，返回存储 URI 和可消费 URL。",
    },
    ("POST", "/api/v1/uploads/media"): {
        "operation_id": "uploadCanvasMedia",
        "summary": "上传画布图片或视频",
        "description": "上传图片或视频素材，用于在拖放位置创建可继续编排的画布节点。",
    },
    ("POST", "/api/v1/uploads/video-keyframes"): {
        "operation_id": "extractVideoKeyframes",
        "summary": "提取视频关键帧",
        "description": "从已保存的视频中提取代表帧，并登记为可复用的图片素材。",
    },
    ("GET", "/api/v1/video-jobs/{job_id}/artifacts/{artifact_id}/content"): {
        "operation_id": "getArtifactContent",
        "summary": "读取产物内容",
        "description": "流式返回项目产物，或重定向到公共 CDN。",
    },
    ("GET", "/api/v1/media"): {
        "operation_id": "getMediaByUri",
        "summary": "按 URI 读取媒体",
        "description": "代理读取本地、S3/R2 或相对存储路径。",
    },
    ("GET", "/api/v1/templates"): {
        "operation_id": "listTemplates",
        "summary": "列出创作模板",
        "description": "返回 UGC 模板、钩子和模板元数据。",
    },
    ("POST", "/api/v1/templates/apply"): {
        "operation_id": "applyTemplate",
        "summary": "应用创作模板",
        "description": "填充模板槽位并返回可执行提示词。",
    },
    ("GET", "/api/v1/media-models"): {
        "operation_id": "listMediaModels",
        "summary": "列出媒体模型",
        "description": "返回 LLM 多模态渠道、图片视频模型、能力和配置状态。",
    },
    ("GET", "/api/v1/admin/provider-configs"): {
        "operation_id": "listProviderConfigs",
        "summary": "列出管理员渠道配置",
        "description": "仅管理员可见；密钥只返回脱敏值。",
    },
    ("PUT", "/api/v1/admin/provider-configs/{provider}/{capability}"): {
        "operation_id": "updateProviderConfig",
        "summary": "保存管理员渠道配置",
        "description": "仅管理员可修改；凭据加密存储并清理运行时缓存。",
    },
    ("DELETE", "/api/v1/admin/provider-configs/{provider}/{capability}"): {
        "operation_id": "deleteProviderConfig",
        "summary": "删除管理员渠道配置",
        "description": "删除数据库覆盖并回退到环境变量配置。",
    },
    ("POST", "/api/v1/admin/provider-configs/{provider}/{capability}/test"): {
        "operation_id": "testProviderConfig",
        "summary": "测试渠道配置",
        "description": "仅管理员可用；验证凭据和 LLM 连接状态。",
    },
    ("POST", "/api/v1/admin/provider-configs/{provider}/{capability}/models"): {
        "operation_id": "listProviderModels",
        "summary": "获取渠道模型列表",
        "description": "仅管理员可用；由服务端使用当前或草稿凭据读取渠道模型，凭据不会返回前端。",
    },
}


def configure_openapi_routes(app: FastAPI) -> None:
    """Apply metadata and common errors, and fail tests on undocumented APIs."""

    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        method = next(
            (candidate for candidate in route.methods or [] if candidate != "HEAD"),
            "GET",
        )
        metadata = OPERATIONS.get((method, route.path))
        if not metadata:
            continue
        route.operation_id = metadata["operation_id"]
        route.unique_id = metadata["operation_id"]
        route.summary = metadata["summary"]
        route.description = metadata["description"]
        route.responses.update(metadata.get("responses") or {})
        route.responses.setdefault(400, {"description": "请求参数或业务状态不合法"})
        if "{job_id}" in route.path:
            route.responses.setdefault(404, {"description": "项目或目标资源不存在"})
    # FastAPI's OpenAPI builder may retain a route's generated unique ID.
    # Normalize the final document as well, so clients receive the stable IDs
    # from OPERATIONS regardless of the installed FastAPI version.
    from fastapi.openapi.utils import get_openapi

    def custom_openapi() -> dict[str, Any]:
        if app.openapi_schema:
            return app.openapi_schema
        schema = get_openapi(
            title=app.title,
            version=app.version,
            summary=app.summary,
            description=app.description,
            routes=app.routes,
            tags=app.openapi_tags,
            contact=app.contact,
            license_info=app.license_info,
        )
        schema.setdefault("components", {}).setdefault("securitySchemes", {})[
            "cookieAuth"
        ] = {"type": "apiKey", "in": "cookie", "name": "boombuble_session"}
        public_paths = {"/healthz", "/api/v1/auth/login", "/api/v1/auth/logout"}
        for path, path_item in schema.get("paths", {}).items():
            if path in public_paths:
                continue
            for operation in path_item.values():
                if isinstance(operation, dict) and "operationId" in operation:
                    operation["security"] = [{"cookieAuth": []}]
        for (method, path), metadata in OPERATIONS.items():
            operation = schema.get("paths", {}).get(path, {}).get(method.lower())
            if not operation:
                continue
            operation["operationId"] = metadata["operation_id"]
            operation["summary"] = metadata["summary"]
            operation["description"] = metadata["description"]
            for code, response in (metadata.get("responses") or {}).items():
                operation.setdefault("responses", {})[str(code)] = response
        app.openapi_schema = schema
        return schema

    app.openapi = custom_openapi  # type: ignore[method-assign]
    app.openapi_schema = None


def undocumented_operations(app: FastAPI) -> list[tuple[str, str]]:
    """Return public API routes missing from the metadata registry."""

    missing: list[tuple[str, str]] = []
    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        for method in route.methods or {"GET"}:
            if method == "HEAD":
                continue
            if (method, route.path) not in OPERATIONS:
                missing.append((method, route.path))
    return sorted(missing)
