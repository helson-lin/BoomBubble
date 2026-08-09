"""ReAct integration runtime: observe, choose one capability, inspect, repeat."""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from types import SimpleNamespace
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from boombuble.llm.factory import get_llm_client
from boombuble.llm.service import chat_structured
from boombuble.media.visual_style import (
    has_explicit_style_lock,
    infer_style_lock,
    looks_like_character_reference,
)
from boombuble.orchestrator.canvas_runtime import sanitize_run_message
from boombuble.orchestrator.canvas_tasks import CanvasTaskService

_request_from_canvas_node = CanvasTaskService.request_from_node
REACT_HEARTBEAT_INTERVAL_SECONDS = 10.0

_CANVAS_MUTATION_TOOLS = {
    "canvas_init",
    "canvas_add_node",
    "canvas_update_node",
    "canvas_connect",
    "canvas_run_node",
}
_ATTACHMENT_CREATION_MARKERS = (
    "生成",
    "制作",
    "创建",
    "新增",
    "做成",
    "转成",
    "转换成",
    "改成",
    "拆解",
    "拆分",
    "改写",
    "续写",
    "添加到画布",
    "放到画布",
    "配音",
    "生图",
    "出图",
)
_ATTACHMENT_READ_ONLY_MARKERS = (
    "讲了什么",
    "讲的什么",
    "说了什么",
    "说的什么",
    "什么内容",
    "总结",
    "概括",
    "分析",
    "解读",
    "阅读",
    "看看",
    "看一下",
    "审核",
    "评价",
    "提取",
    "有什么问题",
)
_ATTACHMENT_VISUAL_SCOPE_MARKERS = (
    "角色",
    "场景",
    "分镜",
    "镜头",
    "关键帧",
    "封面",
    "海报",
    "道具",
    "产品",
)


class ReactDecision(BaseModel):
    action: Literal["tool", "ask", "respond"]
    summary: str = ""
    tool_name: str = ""
    tool_input: dict[str, Any] = Field(default_factory=dict)
    message: str = ""
    options: list[str] = Field(default_factory=list, max_length=4)

    @field_validator("options", mode="before")
    @classmethod
    def normalize_options(cls, value: Any) -> Any:
        """Keep an otherwise valid decision usable when an LLM overproduces choices."""

        if not isinstance(value, list):
            return value
        unique: list[str] = []
        for item in value:
            if not isinstance(item, str):
                continue
            option = item.strip()
            if option and option not in unique:
                unique.append(option)
        if len(unique) <= 4:
            return unique
        fallback = next((item for item in reversed(unique) if item.startswith("其他")), None)
        return [*unique[:3], fallback] if fallback else unique[:4]


TOOL_LABELS: dict[str, str] = {
    "canvas_init": "初始化画布",
    "canvas_add_node": "添加节点",
    "canvas_update_node": "更新节点",
    "canvas_connect": "连线",
    "canvas_run_node": "执行节点",
    "canvas_query": "查询画布/状态",
}


REACT_SYSTEM = """你是 BoomBuble 画布编排 Agent，使用 ReAct 循环工作。
你的职责是对项目画布内的节点进行编排：先搭好节点与连线，再按依赖顺序触发执行并检查结果。
每轮先阅读用户目标、项目上下文和已有 observation，然后只选择一个动作：
- tool：调用一个画布编排工具；工具返回后必须再次检查结果，再决定继续、修正或回复。
- ask：确实缺少会显著影响结果的信息时，只问一个问题并给 2–4 个选项。
- respond：任务已完成或只需要文本回答时回复用户。

可用工具（对应画布 API）：
canvas_init：初始化/重置项目画布（全量写入），对应 PUT /free-graph；参数 nodes（数组）、edges（数组）
canvas_add_node：添加节点，对应 POST /free-graph/nodes；参数 kind(gen_image|gen_video|tts|text|subtitle|bgm|timeline|remove_background|outpaint|upscale|inpaint)、prompt、content、title、model、model_provider、aspect_ratio、image_size、video_resolution、video_mode、duration_sec、variant_count（默认1）、provider、voice、reference_uris、camera_control、operation_config
canvas_update_node：更新节点配置，对应 PUT /free-graph/nodes/{node_id}；参数 node_id 与 canvas_add_node 同
canvas_connect：连接节点（上游 → 下游），对应 POST /free-graph/edges；参数 from、to（均填节点 id）
canvas_run_node：执行节点，对应 POST /free-nodes/run；参数 node_id、可选 force；支持全部画布节点；text 只确认文案就绪，不生成媒体；上游连线节点的产物会自动作为参考/输入注入。已有成功产物时禁止重复执行，只有用户明确要求重跑/重新生成才传 force=true
canvas_query：查询画布与任务状态，对应 GET /free-graph、GET /video-jobs/{id}；参数可选 node_id。返回 has_pending_work=true 或 pending_node_ids 非空时，说明任务尚未完成；即使 nodes/edges 没有变化，也必须继续执行未完成节点或继续等待状态，不得因为重复查询而直接回复完成。重复查询保护只抑制同一个无效观察动作，不代表任务已经完成。

编排原则：
- 复杂任务先规划画布结构：需要几张图、是否要视频、是否要配音，再把节点和连线搭好。
- 文件和附件只提供上下文，不代表用户授权修改画布。用户只是上传、阅读、询问、分析或总结附件时，必须 respond，不得创建节点、连线或执行任务；附件已上传但交付目标不明确时，必须 ask 用户想先分析、生成角色图、生成场景/分镜图还是制作视频。
- 除非用户明确要求把原文保存为可编辑画布内容，否则不要为附件原文创建 text 节点。用户同一条消息已明确要求具体产物时可直接执行，不要重复确认已经说清楚的目标。
- canvas_add_node 的结果会返回系统生成的 node.id；后续 canvas_connect、canvas_update_node、canvas_run_node 必须原样使用这个 id，不要重新生成或猜测节点 id。
- canvas_add_node 的结果中会返回 `node_id`；后续操作必须使用该字段。若目标 ID 不存在，工具会返回当前可用节点列表，读取列表后改用真实 ID，不要继续猜测 ID。
- 创建角色设定图时使用 reference_role="character"；用户明确指定画风后，同一项目的相关生图/生视频节点沿用返回结果中的 styleLock。
- 可执行节点：gen_image、gen_video、tts、text。text 执行仅确认文案就绪（不生成媒体）；配音/生图请用对应 kind。
- 创建或更新 text 节点时，必须把实际拆解后的剧本/场景正文写入 content；prompt 只能写处理指令或留空，不能用 prompt 冒充拆解结果。
- 禁止把 text 节点直接连接到 gen_image 或 gen_video。先分析剧本中与目标画面相关的角色、场景、动作和镜头，把筛选后的内容写进对应媒体节点的 prompt；只有图片素材节点或已生成图片才能作为视觉参考连接。整份剧本不能自动充当某张图片的提示词或参考图。
- 生视频节点必须连接所有相关角色设定图生图节点（多人场景不可只连接一个角色），或配置足够的 reference_uris；配音节点需要文案：写在 tts 的 prompt，或连到上游 text 节点。
- video_model_capabilities 是当前可执行视频模型的官方参数约束。创建/更新 gen_video 时，model、video_resolution、duration_sec、aspect_ratio、video_mode 必须使用所选模型允许的组合；不要猜测或沿用其他模型的默认值。
- 一个 gen_video 节点只生成一个模型允许时长的视频片段。用户要求的总时长超过所选模型单段上限时，必须拆成多个 gen_video 节点并连接到 timeline 节点合成；例如 60 秒目标应按分镜拆成多个合法片段，绝不能把 duration_sec=60 写进单个生视频节点。
- 画风一致性是 Agent 生成图片/视频时的可选增强：用户明确指定画风时，保存为 styleLock 并让后续媒体节点沿用；用户未指定时只提示“可选设置画风”，继续执行，不得等待确认或阻断生成。用户手动运行的自由节点不经过这个提示。
- 模型渠道是可选的执行配置：火山方舟、腾讯混元、NewAPI、APIMart、MiniMax、DeepSeek 都可作为 LLM 多模态渠道；未指定时使用服务端默认渠道。不要把腾讯云 TTS 的 provider 当成混元模型渠道。
- 按依赖顺序执行：文本（可选）→ 生图 → 生视频/配音；每步执行后查询结果，失败则修正节点配置后重试。
- 若 query_guard.repeated >= 2，禁止再次调用完全相同的 canvas_query；应根据当前画布和用户目标选择下一个未完成节点、修正失败节点，或仅在确实满足用户目标后回复。重复查询被抑制时不能把任务判定为完成。
- 生成类结果必须通过 canvas_run_node 写回被执行的同一个节点。
- 如果 completed_nodes 中已有目标节点，且节点 status=success 并有产物，禁止再次调用 canvas_run_node；应查询下一个未完成节点或直接回复。
- 不要输出私有逐步推理。summary 只写一条可展示的决策摘要，例如“已有角色参考图，先生成关键帧”。
- 不要调用不存在的工具。工具失败后应读取错误，修正参数或向用户说明，不要假装成功。
- 如果 continuation=true，说明这是上轮达到行动次数上限后的续跑。
  请读取当前画布、已有 observation 和 previous_trace，继续完成尚未完成的任务；
  不要只回复“可以继续”，也不要从头重复已经完成的节点。
只输出 JSON：
{
  "action": "tool|ask|respond",
  "summary": "可展示的决策摘要",
  "tool_name": "工具名，非 tool 时为空",
  "tool_input": {},
  "message": "ask/respond 的用户可见文本",
  "options": []
}
"""


def _slim(value: Any, limit: int = 5000) -> Any:
    text = json.dumps(value, ensure_ascii=False, default=str)
    if len(text) <= limit:
        return value
    return {"summary": text[:limit] + "…"}


class ReactAgentRuntime:
    def __init__(
        self,
        *,
        job_id: uuid.UUID,
        version: int,
        trace_id: str,
        product_brief: dict[str, Any],
        conversation: list[dict[str, Any]],
        job_meta: dict[str, Any],
        session: Any = None,
        max_steps: int = 32,
        step_timeout_sec: float = 75.0,
        heartbeat_interval_sec: float = REACT_HEARTBEAT_INTERVAL_SECONDS,
        turn_attachments: list[dict[str, Any]] | None = None,
    ) -> None:
        self.job_id = job_id
        self.version = version
        self.trace_id = trace_id
        self.product_brief = product_brief
        self.conversation = conversation
        self.job_meta = job_meta
        self.session = session
        self.max_steps = max_steps
        # Settings enforce production-safe lower bounds. Keeping the runtime
        # injectable at millisecond scale makes timeout behavior deterministic
        # in unit tests without sleeping for a full production interval.
        self.step_timeout_sec = max(0.01, float(step_timeout_sec))
        self.heartbeat_interval_sec = max(0.01, float(heartbeat_interval_sec))
        self.llm_provider = str(job_meta.get("llm_provider") or "").strip() or None
        self.llm_model = str(job_meta.get("llm_model") or "").strip() or None
        self.llm_client = get_llm_client(self.llm_provider)
        self.outputs: dict[str, dict[str, Any]] = {}
        self.observations: list[dict[str, Any]] = []
        self.no_progress_streak = 0
        self.last_query_fingerprint: str | None = None
        self.repeat_query_streak = 0
        self.turn_attachments = [
            dict(item) for item in (turn_attachments or []) if isinstance(item, dict)
        ]
        self.attachment_intent = self._attachment_turn_intent()

    async def run(self) -> AsyncIterator[dict[str, Any]]:
        yield {
            "type": "trace",
            "stage": "observe",
            "status": "success",
            "summary": "已读取当前对话、项目素材和可用领域能力。",
        }
        if self.attachment_intent in {"ambiguous", "needs_visual_scope"}:
            first_attachment = self.turn_attachments[0] if self.turn_attachments else {}
            name = str(first_attachment.get("name") or "附件")
            if self.attachment_intent == "needs_visual_scope":
                message = f"生成《{name}》相关图片前，需要先确定图片与剧本的对应范围。你想先做哪一类？"
                options = ["角色设定图", "场景图", "逐镜头分镜图", "先分析剧本"]
            else:
                message = f"我已收到《{name}》。你希望我先怎么处理？"
                options = ["先分析剧本", "生成角色图", "生成场景/分镜图", "制作视频"]
            yield {
                "type": "question",
                "message": message,
                "options": options,
            }
            yield {"type": "done", "status": "waiting"}
            return
        for step in range(1, self.max_steps + 1):
            completed_nodes = self._completed_nodes(self.job_meta.get("free_graph") or {})
            decision_task = asyncio.create_task(
                chat_structured(
                    system=REACT_SYSTEM,
                    user=json.dumps(
                        {
                            "conversation": self.conversation[-20:],
                            "project": self.product_brief,
                            "current_canvas": _slim(self.job_meta.get("free_graph") or {}),
                            "observations": self.observations[-8:],
                            "completed_tools": list(self.outputs),
                            "completed_nodes": completed_nodes,
                            "pending_node_ids": self._pending_node_ids(
                                self.job_meta.get("free_graph") or {}
                            ),
                            "query_guard": {
                                "repeated": self.repeat_query_streak,
                                "same_canvas": self.repeat_query_streak > 0,
                            },
                            "current_attachment_intent": self.attachment_intent,
                            "video_model_capabilities": self._video_model_capabilities(),
                            "continuation": bool(self.job_meta.get("agent_continuation")),
                            "previous_trace": _slim(
                                (self.job_meta.get("agent_trace") or [])[-20:]
                            ),
                            "step": step,
                        },
                        ensure_ascii=False,
                    ),
                    schema=ReactDecision,
                    client=self.llm_client,
                    model=self.llm_model,
                    image_urls=self._project_image_urls(),
                    max_retries=1,
                )
            )
            loop = asyncio.get_running_loop()
            deadline = loop.time() + self.step_timeout_sec
            try:
                while True:
                    remaining = deadline - loop.time()
                    if remaining <= 0:
                        raise RuntimeError(
                            "Agent 模型响应超时，请检查当前模型配置后重试。"
                        )
                    try:
                        decision, _meta = await asyncio.wait_for(
                            asyncio.shield(decision_task),
                            timeout=min(self.heartbeat_interval_sec, remaining),
                        )
                        break
                    except TimeoutError:
                        if loop.time() >= deadline:
                            raise RuntimeError(
                                "Agent 模型响应超时，请检查当前模型配置后重试。"
                            ) from None
                        yield {
                            "type": "heartbeat",
                            "stage": "decide",
                            "status": "running",
                            "summary": "模型仍在生成回复…",
                        }
            finally:
                if not decision_task.done():
                    decision_task.cancel()
                    await asyncio.gather(decision_task, return_exceptions=True)
            yield {
                "type": "trace",
                "stage": "decide",
                "status": "success",
                "summary": decision.summary or "已选择下一步行动。",
            }

            if decision.action in {"ask", "respond"}:
                message = decision.message.strip() or (
                    "请补充一个关键条件。" if decision.action == "ask" else "任务已处理完成。"
                )
                yield {
                    "type": "question" if decision.action == "ask" else "message.start",
                    "message": message if decision.action == "ask" else "",
                    "options": decision.options if decision.action == "ask" else [],
                }
                if decision.action == "respond":
                    for chunk in _chunks(message):
                        yield {"type": "message.delta", "delta": chunk}
                    yield {"type": "message.done", "message": message}
                yield {
                    "type": "done",
                    "status": "waiting" if decision.action == "ask" else "complete",
                }
                return

            tool_name = decision.tool_name.strip()
            call_id = f"call_{uuid.uuid4().hex[:10]}"
            if tool_name not in TOOL_LABELS:
                self.observations.append({"tool": tool_name, "ok": False, "error": "工具未注册"})
                yield {
                    "type": "tool.result",
                    "id": call_id,
                    "name": tool_name,
                    "label": tool_name or "未知工具",
                    "status": "failed",
                    "summary": "工具未注册，Agent 将重新选择。",
                }
                continue

            if tool_name == "canvas_run_node":
                requested_node_id = str(decision.tool_input.get("node_id") or "")
                if await self._node_exists(requested_node_id):
                    style_question = await self._ensure_style_lock(requested_node_id)
                else:
                    style_question = None
                if style_question is not None:
                    yield {
                        "type": "trace",
                        "stage": "style",
                        "status": "info",
                        "summary": style_question[0],
                    }

            yield {
                "type": "tool.call",
                "id": call_id,
                "name": tool_name,
                "label": TOOL_LABELS[tool_name],
                "status": "running",
                "summary": decision.summary,
                "arguments": decision.tool_input,
            }
            try:
                before_graph = self._graph_fingerprint()
                output, artifacts = await self._execute(tool_name, decision.tool_input)
                self._sync_graph(output)
                after_graph = self._graph_fingerprint()
                # Queries are observational by design. They may legitimately
                # return the same graph several times, so never count them as
                # a no-progress loop. Only mutating actions and a skipped
                # completed-node execution participate in this guard.
                if tool_name != "canvas_query" and (
                    output.get("skipped") or before_graph == after_graph
                ):
                    self.no_progress_streak += 1
                else:
                    self.no_progress_streak = 0
                if tool_name == "canvas_query":
                    if output.get("skipped"):
                        self.repeat_query_streak += 1
                    else:
                        self.repeat_query_streak = 0
                else:
                    # A mutation starts a new observation cycle. Even when a
                    # mutation is idempotent (for example, updating a field
                    # to its current value), the next query must be allowed to
                    # read the authoritative canvas again instead of inheriting
                    # the previous query's duplicate guard.
                    self.last_query_fingerprint = None
                    self.repeat_query_streak = 0
                self.outputs[tool_name] = output
                if output.get("task_id") and output.get("status") == "pending":
                    yield {
                        "type": "task.pending",
                        "task_id": str(output["task_id"]),
                        "node_id": str(output.get("node_id") or ""),
                    }
                observation = {
                    "tool": tool_name,
                    "ok": output.get("ok", True) is not False,
                    "result": _slim(output),
                }
                self.observations.append(observation)
                yield {
                    "type": "tool.result",
                    "id": call_id,
                    "name": tool_name,
                    "label": TOOL_LABELS[tool_name],
                    "status": (
                        "failed"
                        if output.get("ok") is False
                        else "skipped"
                        if output.get("skipped")
                        else "success"
                    ),
                    "summary": str(output.get("message") or "调用完成"),
                    # Keep the authoritative graph complete for the dashboard;
                    # the compact observation above is the only LLM-facing
                    # representation and remains bounded.
                    "output": output,
                    "_artifacts": artifacts,
                }
                if self.no_progress_streak >= 4:
                    message = "连续动作没有带来新的画布变化，已停止本轮以避免循环。"
                    yield {"type": "message.start", "message": ""}
                    for chunk in _chunks(message):
                        yield {"type": "message.delta", "delta": chunk}
                    yield {"type": "message.done", "message": message}
                    yield {"type": "done", "status": "complete"}
                    return
            except Exception as exc:  # noqa: BLE001
                safe_error = sanitize_run_message(str(exc))
                self.observations.append({"tool": tool_name, "ok": False, "error": safe_error})
                yield {
                    "type": "tool.result",
                    "id": call_id,
                    "name": tool_name,
                    "label": TOOL_LABELS[tool_name],
                    "status": "failed",
                    "summary": safe_error,
                }

        message = "已达到本轮最大行动次数。我保留了调用记录，请确认是否继续。"
        yield {"type": "message.start", "message": ""}
        for chunk in _chunks(message):
            yield {"type": "message.delta", "delta": chunk}
        yield {"type": "message.done", "message": message}
        yield {
            "type": "question",
            "message": "本轮行动次数已用完，是否继续执行剩余步骤？",
            "options": ["继续执行"],
        }
        yield {"type": "done", "status": "limit"}

    def _project_image_urls(self) -> list[str]:
        """Return image inputs for vision-capable channel models."""

        assets = self.product_brief.get("assets")
        if not isinstance(assets, dict):
            return []
        images = assets.get("images")
        if not isinstance(images, list):
            return []
        return [str(item).strip() for item in images if str(item).strip()][:9]

    @staticmethod
    def _completed_nodes(graph: dict[str, Any]) -> list[dict[str, Any]]:
        completed: list[dict[str, Any]] = []
        for node in graph.get("nodes") or []:
            if not isinstance(node, dict) or node.get("status") != "success":
                continue
            kind = str(node.get("kind") or "")
            has_output = bool(
                node.get("outputUri")
                or node.get("remoteUrl")
                or node.get("artifactIds")
                or (kind == "text" and (node.get("content") or node.get("prompt")))
            )
            if not has_output:
                continue
            completed.append(
                {
                    "node_id": str(node.get("id") or ""),
                    "kind": kind,
                    "title": str(node.get("title") or ""),
                    "status": "success",
                    "output_uri": node.get("outputUri") or node.get("remoteUrl"),
                    "artifact_ids": list(node.get("artifactIds") or []),
                }
            )
        return completed

    @staticmethod
    def _pending_node_ids(graph: dict[str, Any]) -> list[str]:
        """Return nodes that still need execution or status observation.

        ``canvas_query`` is also used as a poll for generation nodes. A
        stable nodes/edges structure is not completion: an idle or running
        node can receive its output later without changing the graph shape.
        Treat every non-terminal node as pending so the repeat-query guard
        cannot terminate an active workflow prematurely.
        """

        pending: list[str] = []
        for node in graph.get("nodes") or []:
            if not isinstance(node, dict):
                continue
            status = str(node.get("status") or "idle").strip().lower()
            # Only a successful node is complete. Failed/cancelled nodes are
            # still unfinished from the user's perspective and must remain
            # visible to the Agent for repair or an explicit explanation.
            if status != "success":
                pending.append(str(node.get("id") or ""))
        return [node_id for node_id in pending if node_id]

    def _sync_graph(self, output: dict[str, Any]) -> None:
        nodes = output.get("nodes")
        edges = output.get("edges")
        if not isinstance(nodes, list) or not isinstance(edges, list):
            return
        self.job_meta["free_graph"] = {
            "nodes": nodes,
            "edges": edges,
            **({"styleLock": output.get("styleLock")} if output.get("styleLock") else {}),
        }

    def _graph_fingerprint(self) -> str:
        return json.dumps(
            self.job_meta.get("free_graph") or {},
            ensure_ascii=False,
            sort_keys=True,
            default=str,
        )

    @staticmethod
    def _video_model_capabilities() -> list[dict[str, Any]]:
        from boombuble.media.model_catalog import catalog_payload

        return [
            {
                key: item.get(key)
                for key in (
                    "id",
                    "label",
                    "provider",
                    "is_default",
                    "duration_options",
                    "default_duration",
                    "resolutions",
                    "default_resolution",
                    "resolution_duration_options",
                    "aspect_ratios",
                    "modes",
                    "max_reference_images",
                )
            }
            for item in catalog_payload().get("video_models") or []
        ]

    def _video_node_constraint(
        self, node: dict[str, Any]
    ) -> dict[str, Any] | None:
        if str(node.get("kind") or "") != "gen_video":
            return None
        from boombuble.media.model_catalog import validate_video_parameters
        from boombuble.pipeline_options import resolve_video_model

        model = str(
            node.get("model")
            or resolve_video_model(
                job_meta=self.job_meta,
                product_brief=self.product_brief,
            )
        )
        provider = str(
            node.get("model_provider")
            or node.get("modelProvider")
            or self.job_meta.get("video_provider")
            or ""
        )
        duration = node.get("duration_sec", node.get("durationSec"))
        resolution = node.get("video_resolution", node.get("videoResolution"))
        aspect_ratio = node.get("aspect_ratio", node.get("aspectRatio"))
        return validate_video_parameters(
            model_id=model,
            provider=provider or None,
            duration=int(duration) if duration is not None else None,
            resolution=str(resolution) if resolution else None,
            aspect_ratio=str(aspect_ratio) if aspect_ratio else None,
        )

    @staticmethod
    def _video_constraint_rejection(
        graph: dict[str, Any], constraint: dict[str, Any]
    ) -> dict[str, Any]:
        return {
            "ok": False,
            "error": constraint["error"],
            "message": constraint["message"],
            "capabilities": constraint["capabilities"],
            "instruction": "按能力表修正单段参数；总时长超限时拆成多个视频节点并用时间线合成",
            **graph,
        }

    def _attachment_turn_intent(self) -> str:
        if not self.turn_attachments:
            return "none"
        latest_user_text = next(
            (
                str(item.get("content") or "").strip().lower()
                for item in reversed(self.conversation)
                if isinstance(item, dict) and item.get("role") == "user"
            ),
            "",
        )
        if any(marker in latest_user_text for marker in _ATTACHMENT_CREATION_MARKERS):
            wants_unspecified_images = (
                "生图" in latest_user_text
                or "出图" in latest_user_text
                or ("生成" in latest_user_text and "图" in latest_user_text)
            )
            has_visual_scope = any(
                marker in latest_user_text for marker in _ATTACHMENT_VISUAL_SCOPE_MARKERS
            )
            if wants_unspecified_images and not has_visual_scope:
                return "needs_visual_scope"
            return "creation"
        if any(marker in latest_user_text for marker in _ATTACHMENT_READ_ONLY_MARKERS):
            return "read_only"
        return "ambiguous"

    @staticmethod
    def _contains_text_media_connection(
        nodes: list[dict[str, Any]], edges: list[dict[str, Any]]
    ) -> bool:
        kinds = {
            str(node.get("id") or ""): str(node.get("kind") or "")
            for node in nodes
            if isinstance(node, dict)
        }
        return any(
            kinds.get(str(edge.get("from") or "")) == "text"
            and kinds.get(str(edge.get("to") or "")) in {"gen_image", "gen_video"}
            for edge in edges
            if isinstance(edge, dict)
        )

    @staticmethod
    def _text_media_connection_rejection(graph: dict[str, Any]) -> dict[str, Any]:
        return {
            "ok": False,
            "error": "agent_text_media_connection_forbidden",
            "message": (
                "不能把整份文本或剧本直接连接到图片/视频节点；"
                "请先提取与目标画面相关的内容并写入媒体节点提示词"
            ),
            **graph,
        }

    def _allows_force_rerun(self) -> bool:
        text = " ".join(
            str(item.get("content") or "")
            for item in self.conversation[-4:]
            if isinstance(item, dict) and item.get("role") == "user"
        )
        return any(marker in text for marker in ("重新生成", "重跑", "再生成", "换一版", "重做"))

    async def _execute(
        self, tool_name: str, args: dict[str, Any]
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        from boombuble.orchestrator.canvas import CanvasService

        canvas = CanvasService(self.session)
        if self.attachment_intent == "read_only" and tool_name in _CANVAS_MUTATION_TOOLS:
            graph = await canvas.get_graph(self.job_id)
            return {
                "ok": False,
                "error": "attachment_read_only_turn",
                "message": "本轮只请求阅读或分析附件，未授权修改画布",
                **graph,
            }, []
        if tool_name == "canvas_init":
            nodes = [item for item in (args.get("nodes") or []) if isinstance(item, dict)]
            edges = [item for item in (args.get("edges") or []) if isinstance(item, dict)]
            for node in nodes:
                constraint = self._video_node_constraint(node)
                if constraint:
                    graph = await canvas.get_graph(self.job_id)
                    return self._video_constraint_rejection(graph, constraint), []
            if self._contains_text_media_connection(nodes, edges):
                graph = await canvas.get_graph(self.job_id)
                return self._text_media_connection_rejection(graph), []
            graph = await canvas.replace_graph(
                self.job_id,
                nodes,
                edges,
            )
            return {"message": "画布已初始化", **graph}, []
        if tool_name == "canvas_add_node":
            if str(args.get("kind") or "") == "text":
                args = self._normalize_text_node_args(args)
            constraint = self._video_node_constraint(args)
            if constraint:
                graph = await canvas.get_graph(self.job_id)
                return self._video_constraint_rejection(graph, constraint), []
            graph = await canvas.upsert_node(self.job_id, args)
            node = next(
                (n for n in graph["nodes"] if n.get("id") == args.get("id")),
                graph["nodes"][-1] if graph["nodes"] else None,
            )
            actual_node_id = str((node or {}).get("id") or "")
            return {
                "message": "节点已添加",
                "node": node,
                "node_id": actual_node_id,
                **graph,
            }, []
        if tool_name == "canvas_update_node":
            node_id = str(args.get("node_id") or args.get("id") or "")
            if not node_id:
                raise ValueError("node_id is required")
            payload = {k: v for k, v in args.items() if k != "node_id"}
            if str(payload.get("kind") or "") == "text":
                payload = self._normalize_text_node_args(payload)
            payload["id"] = node_id
            current_graph = await canvas.get_graph(self.job_id)
            prospective_nodes = [
                {**node, **payload} if str(node.get("id") or "") == node_id else node
                for node in current_graph["nodes"]
            ]
            prospective_node = next(
                (
                    node
                    for node in prospective_nodes
                    if str(node.get("id") or "") == node_id
                ),
                None,
            )
            constraint = (
                self._video_node_constraint(prospective_node)
                if prospective_node is not None
                else None
            )
            if constraint:
                return self._video_constraint_rejection(current_graph, constraint), []
            if self._contains_text_media_connection(
                prospective_nodes, current_graph["edges"]
            ):
                return self._text_media_connection_rejection(current_graph), []
            graph = await canvas.upsert_node(self.job_id, payload)
            node = next((n for n in graph["nodes"] if n.get("id") == node_id), None)
            return {"message": "节点已更新", "node": node, **graph}, []
        if tool_name == "canvas_connect":
            graph = await canvas.get_graph(self.job_id)
            source = next(
                (
                    node
                    for node in graph["nodes"]
                    if str(node.get("id") or "") == str(args.get("from") or "")
                ),
                None,
            )
            target = next(
                (
                    node
                    for node in graph["nodes"]
                    if str(node.get("id") or "") == str(args.get("to") or "")
                ),
                None,
            )
            if (
                source is not None
                and target is not None
                and source.get("kind") == "text"
                and target.get("kind") in {"gen_image", "gen_video"}
            ):
                return self._text_media_connection_rejection(graph), []
            graph = await canvas.add_edge(
                self.job_id,
                str(args.get("from") or ""),
                str(args.get("to") or ""),
            )
            return {"message": "连线已建立", **graph}, []
        if tool_name == "canvas_run_node":
            node_id = str(args.get("node_id") or "")
            graph = await canvas.get_graph(self.job_id)
            if not any(str(n.get("id") or "") == node_id for n in graph["nodes"]):
                available_nodes = [
                    {
                        "node_id": str(n.get("id") or ""),
                        "kind": str(n.get("kind") or ""),
                        "title": str(n.get("title") or ""),
                        "status": str(n.get("status") or "idle"),
                    }
                    for n in graph["nodes"]
                ]
                return {
                    "ok": False,
                    "error": "node_not_found",
                    "message": f"节点 {node_id or '（空）'} 不存在，请从 available_nodes 选择真实 node_id",
                    "requested_node_id": node_id,
                    "available_nodes": available_nodes,
                    **graph,
                }, []
            return await self._run_canvas_node(
                canvas,
                node_id,
                force=bool(args.get("force")) and self._allows_force_rerun(),
            )
        if tool_name == "canvas_query":
            node_id = str(args.get("node_id") or "").strip() or None
            # Always read a fresh graph. Generation providers can update a
            # node's status/output without changing nodes or edges; reusing a
            # previous query snapshot would make async progress invisible.
            graph = await canvas.get_graph(self.job_id)
            durable_tasks = (
                await CanvasTaskService(self.session).list(self.job_id)
                if hasattr(self.session, "scalars")
                else []
            )
            active_tasks = [task for task in durable_tasks if task.status in {"pending", "running"}]
            pending_node_ids = list(
                dict.fromkeys(
                    self._pending_node_ids(graph)
                    + [str(task.node_id) for task in active_tasks if task.node_id]
                )
            )
            fingerprint = json.dumps(
                {
                    "node_id": node_id,
                    "nodes": graph.get("nodes") or [],
                    "edges": graph.get("edges") or [],
                },
                ensure_ascii=False,
                sort_keys=True,
                default=str,
            )
            if fingerprint == self.last_query_fingerprint:
                return {
                    "ok": True,
                    "skipped": True,
                    "message": "画布状态未变化，已跳过重复查询",
                    "query_fingerprint": fingerprint,
                    "pending_node_ids": pending_node_ids,
                    "has_pending_work": bool(pending_node_ids),
                    **graph,
                }, []
            self.last_query_fingerprint = fingerprint
            node = None
            if node_id:
                node = next(
                    (n for n in graph["nodes"] if str(n.get("id") or "") == node_id),
                    None,
                )
            return {
                "message": "节点状态" if node_id else "画布状态",
                "node": node,
                "pending_node_ids": pending_node_ids,
                "has_pending_work": bool(pending_node_ids),
                **graph,
            }, []
        raise ValueError(f"工具未注册: {tool_name}")

    async def _node_exists(self, node_id: str) -> bool:
        if not node_id or self.session is None:
            return False
        from boombuble.orchestrator.canvas import CanvasService

        graph = await CanvasService(self.session).get_graph(self.job_id)
        return any(str(node.get("id") or "") == node_id for node in graph["nodes"])

    @staticmethod
    def _normalize_text_node_args(args: dict[str, Any]) -> dict[str, Any]:
        """Keep actual text-node content separate from execution instructions."""

        normalized = dict(args)
        content = str(normalized.get("content") or "").strip()
        normalized["content"] = content
        normalized["prompt"] = str(normalized.get("prompt") or "").strip()
        return normalized

    async def _ensure_style_lock(self, node_id: str) -> tuple[str, list[str]] | None:
        """Apply an explicitly chosen visual lock, or return an optional notice.

        The lock is project-scoped and is persisted before the media runner is
        called. Only user messages participate in inference; the Agent's own
        suggested options must never accidentally count as user confirmation.
        A missing lock is informational only: Agent generation must continue.
        """

        from boombuble.orchestrator.canvas import CanvasService

        canvas = CanvasService(self.session)
        graph = await canvas.get_graph(self.job_id)
        node = next((item for item in graph["nodes"] if item.get("id") == node_id), None)
        if node is None:
            raise ValueError(f"node not found: {node_id}")
        if node.get("kind") not in ("gen_image", "gen_video"):
            return None

        graph_lock = graph.get("styleLock")
        node_lock = node.get("styleLock")
        if has_explicit_style_lock(graph_lock):
            if node_lock != graph_lock:
                await canvas.set_style_lock(self.job_id, str(graph_lock), graph=graph)
            return None
        if has_explicit_style_lock(node_lock):
            await canvas.set_style_lock(self.job_id, str(node_lock), graph=graph)
            return None

        user_texts = [
            item.get("content")
            for item in self.conversation
            if isinstance(item, dict) and item.get("role") == "user"
        ]
        inferred = infer_style_lock(*user_texts, self.product_brief.get("style"))
        if not inferred:
            # A follow-up such as “第一个” is a valid confirmation after the
            # previous turn displayed the four style buttons. Resolve it to
            # the corresponding option before asking the user again.
            options = [
                str(item).strip()
                for item in (self.job_meta.get("agent_question_options") or [])
                if str(item).strip()
            ]
            latest = str(user_texts[-1] if user_texts else "").strip().lower()
            ordinal_map = {
                "第一个": 0,
                "第一种": 0,
                "1": 0,
                "第2个": 1,
                "第二个": 1,
                "第二种": 1,
                "2": 1,
                "第3个": 2,
                "第三个": 2,
                "第三种": 2,
                "3": 2,
                "第4个": 3,
                "第四个": 3,
                "第四种": 3,
                "4": 3,
            }
            selected_index = ordinal_map.get(latest)
            if selected_index is not None and selected_index < len(options):
                inferred = infer_style_lock(options[selected_index])
            elif latest in {item.lower() for item in options}:
                inferred = infer_style_lock(latest)
        if inferred:
            await canvas.set_style_lock(self.job_id, inferred, graph=graph)
            return None

        return (
            "当前未指定画风；画风一致性是可选设置，可以稍后补充。若指定后，Agent 会让后续图片和视频保持一致；现在继续按当前提示生成。",
            [],
        )

    async def _run_canvas_node(
        self, canvas: Any, node_id: str, *, force: bool = False
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """Execute one canvas node; upstream wired artifacts become inputs."""
        graph = await canvas.get_graph(self.job_id)
        node = next((n for n in graph["nodes"] if n.get("id") == node_id), None)
        if node is None:
            raise ValueError(f"node not found: {node_id}")
        kind = node.get("kind")
        if kind not in {
            "gen_image",
            "gen_video",
            "tts",
            "text",
            "subtitle",
            "bgm",
            "timeline",
            "remove_background",
            "outpaint",
            "upscale",
            "inpaint",
        }:
            raise ValueError(f"节点类型不可执行: {kind}")

        if not force and self._node_is_complete(node):
            return {
                "message": "节点已完成，已跳过重复执行",
                "skipped": True,
                "node": node,
                **graph,
            }, []

        if kind == "gen_video":
            character_nodes = [
                candidate
                for candidate in graph["nodes"]
                if candidate.get("kind") == "gen_image"
                and candidate.get("id") != node_id
                and (
                    candidate.get("referenceRole") == "character"
                    or looks_like_character_reference(
                        candidate.get("title"), candidate.get("prompt")
                    )
                )
            ]
            if character_nodes:
                existing_edges = {(edge.get("from"), edge.get("to")) for edge in graph["edges"]}
                for character in character_nodes:
                    pair = (character.get("id"), node_id)
                    if pair not in existing_edges:
                        graph = await canvas.add_edge(
                            self.job_id,
                            str(character.get("id") or ""),
                            node_id,
                        )
                        existing_edges.add(pair)

        request = _request_from_canvas_node(
            job=SimpleNamespace(
                id=self.job_id,
                current_version=int(self.version or 1),
                meta=dict(self.job_meta or {}),
                product_brief=dict(self.product_brief or {}),
            ),
            graph=graph,
            node=node,
        )
        task = await CanvasTaskService(self.session).enqueue_explicit(
            self.job_id,
            request,
            force=force,
            client_request_id=f"agent:{uuid.uuid4()}",
            created_by_user_id=None,
            source="agent",
        )
        return {
            "ok": True,
            "message": "节点任务已进入后台队列",
            "task_id": str(task.id),
            "node_id": node_id,
            "status": "pending",
            **graph,
        }, []

    @staticmethod
    def _node_is_complete(node: dict[str, Any]) -> bool:
        if node.get("status") != "success":
            return False
        kind = str(node.get("kind") or "")
        return bool(
            node.get("outputUri")
            or node.get("remoteUrl")
            or node.get("artifactIds")
            or (kind == "text" and (node.get("content") or node.get("prompt")))
        )


def _chunks(text: str, size: int = 8) -> list[str]:
    return [text[index : index + size] for index in range(0, len(text), size)]
