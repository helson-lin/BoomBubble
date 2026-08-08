"""ReAct integration runtime: observe, choose one capability, inspect, repeat."""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from typing import Any, Literal

from pydantic import BaseModel, Field

from boombuble.agents.free_node import (
    run_gen_image,
    run_gen_tts,
    run_gen_video,
    run_text,
)
from boombuble.llm.factory import get_llm_client
from boombuble.llm.service import chat_structured
from boombuble.media.visual_style import (
    has_explicit_style_lock,
    infer_style_lock,
    looks_like_character_reference,
)
from boombuble.orchestrator.canvas_ports import validate_graph
from boombuble.orchestrator.canvas_runtime import (
    append_run_history,
    build_run_snapshot,
    execution_payload,
    node_input_fingerprint,
)
from boombuble.provider_config import (
    effective_config,
    get_provider_override,
    provider_runtime_snapshot,
)


class ReactDecision(BaseModel):
    action: Literal["tool", "ask", "respond"]
    summary: str = ""
    tool_name: str = ""
    tool_input: dict[str, Any] = Field(default_factory=dict)
    message: str = ""
    options: list[str] = Field(default_factory=list, max_length=4)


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
canvas_add_node：添加节点，对应 POST /free-graph/nodes；参数 kind(gen_image|gen_video|tts|text)、prompt、content、title、model、model_provider、aspect_ratio、image_size、video_resolution、video_mode、duration_sec、variant_count（默认1）、provider、voice、reference_uris、camera_control
canvas_update_node：更新节点配置，对应 PUT /free-graph/nodes/{node_id}；参数 node_id 与 canvas_add_node 同
canvas_connect：连接节点（上游 → 下游），对应 POST /free-graph/edges；参数 from、to（均填节点 id）
canvas_run_node：执行节点，对应 POST /free-nodes/run；参数 node_id、可选 force；支持 gen_image/gen_video/tts/text；text 只确认文案就绪，不生成媒体；上游连线节点的产物会自动作为参考/输入注入。已有成功产物时禁止重复执行，只有用户明确要求重跑/重新生成才传 force=true
canvas_query：查询画布与任务状态，对应 GET /free-graph、GET /video-jobs/{id}；参数可选 node_id。返回 has_pending_work=true 或 pending_node_ids 非空时，说明任务尚未完成；即使 nodes/edges 没有变化，也必须继续执行未完成节点或继续等待状态，不得因为重复查询而直接回复完成。重复查询保护只抑制同一个无效观察动作，不代表任务已经完成。

编排原则：
- 复杂任务先规划画布结构：需要几张图、是否要视频、是否要配音，再把节点和连线搭好。
- canvas_add_node 的结果会返回系统生成的 node.id；后续 canvas_connect、canvas_update_node、canvas_run_node 必须原样使用这个 id，不要重新生成或猜测节点 id。
- canvas_add_node 的结果中会返回 `node_id`；后续操作必须使用该字段。若目标 ID 不存在，工具会返回当前可用节点列表，读取列表后改用真实 ID，不要继续猜测 ID。
- 创建角色设定图时使用 reference_role="character"；用户明确指定画风后，同一项目的相关生图/生视频节点沿用返回结果中的 styleLock。
- 可执行节点：gen_image、gen_video、tts、text。text 执行仅确认文案就绪（不生成媒体）；配音/生图请用对应 kind。
- 创建或更新 text 节点时，必须把实际拆解后的剧本/场景正文写入 content；prompt 只能写处理指令或留空，不能用 prompt 冒充拆解结果。
- 生视频节点必须连接所有相关角色设定图生图节点（多人场景不可只连接一个角色），或配置足够的 reference_uris；配音节点需要文案：写在 tts 的 prompt，或连到上游 text 节点。
- 画风一致性是 Agent 生成图片/视频时的可选增强：用户明确指定画风时，保存为 styleLock 并让后续媒体节点沿用；用户未指定时只提示“可选设置画风”，继续执行，不得等待确认或阻断生成。用户手动运行的自由节点不经过这个提示。
- 模型渠道是可选的执行配置：火山方舟、腾讯混元、NewAPI、MiniMax、DeepSeek 都可作为 LLM 多模态渠道；未指定时使用服务端默认渠道。不要把腾讯云 TTS 的 provider 当成混元模型渠道。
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
    ) -> None:
        self.job_id = job_id
        self.version = version
        self.trace_id = trace_id
        self.product_brief = product_brief
        self.conversation = conversation
        self.job_meta = job_meta
        self.session = session
        self.max_steps = max_steps
        self.llm_provider = str(job_meta.get("llm_provider") or "").strip() or None
        self.llm_model = str(job_meta.get("llm_model") or "").strip() or None
        self.llm_client = get_llm_client(self.llm_provider)
        self.outputs: dict[str, dict[str, Any]] = {}
        self.observations: list[dict[str, Any]] = []
        self.no_progress_streak = 0
        self.last_query_fingerprint: str | None = None
        self.repeat_query_streak = 0

    async def run(self) -> AsyncIterator[dict[str, Any]]:
        yield {
            "type": "trace",
            "stage": "observe",
            "status": "success",
            "summary": "已读取当前对话、项目素材和可用领域能力。",
        }
        for step in range(1, self.max_steps + 1):
            completed_nodes = self._completed_nodes(
                self.job_meta.get("free_graph") or {}
            )
            decision, _meta = await chat_structured(
                system=REACT_SYSTEM,
                user=json.dumps(
                    {
                        "conversation": self.conversation[-20:],
                        "project": self.product_brief,
                        "current_canvas": _slim(
                            self.job_meta.get("free_graph") or {}
                        ),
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
                        "continuation": bool(
                            self.job_meta.get("agent_continuation")
                        ),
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
            yield {
                "type": "trace",
                "stage": "decide",
                "status": "success",
                "summary": decision.summary or "已选择下一步行动。",
            }

            if decision.action in {"ask", "respond"}:
                message = decision.message.strip() or (
                    "请补充一个关键条件。"
                    if decision.action == "ask"
                    else "任务已处理完成。"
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
                self.observations.append(
                    {"tool": tool_name, "ok": False, "error": "工具未注册"}
                )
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
                self.observations.append(
                    {"tool": tool_name, "ok": False, "error": str(exc)}
                )
                yield {
                    "type": "tool.result",
                    "id": call_id,
                    "name": tool_name,
                    "label": TOOL_LABELS[tool_name],
                    "status": "failed",
                    "summary": str(exc),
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
            **(
                {"styleLock": output.get("styleLock")}
                if output.get("styleLock")
                else {}
            ),
        }

    def _graph_fingerprint(self) -> str:
        return json.dumps(
            self.job_meta.get("free_graph") or {},
            ensure_ascii=False,
            sort_keys=True,
            default=str,
        )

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
        if tool_name == "canvas_init":
            graph = await canvas.replace_graph(
                self.job_id,
                args.get("nodes") or [],
                args.get("edges") or [],
            )
            return {"message": "画布已初始化", **graph}, []
        if tool_name == "canvas_add_node":
            if str(args.get("kind") or "") == "text":
                args = self._normalize_text_node_args(args)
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
            graph = await canvas.upsert_node(self.job_id, payload)
            node = next(
                (n for n in graph["nodes"] if n.get("id") == node_id), None
            )
            return {"message": "节点已更新", "node": node, **graph}, []
        if tool_name == "canvas_connect":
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
            pending_node_ids = self._pending_node_ids(graph)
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
        if kind not in ("gen_image", "gen_video", "tts", "text"):
            raise ValueError(f"节点类型不可执行: {kind}")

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
                existing_edges = {
                    (edge.get("from"), edge.get("to"))
                    for edge in graph["edges"]
                }
                for character in character_nodes:
                    pair = (character.get("id"), node_id)
                    if pair not in existing_edges:
                        graph = await canvas.add_edge(
                            self.job_id,
                            str(character.get("id") or ""),
                            node_id,
                        )
                        existing_edges.add(pair)

        # Agent execution shares the same final graph contract as the REST
        # runner. This catches malformed legacy/local graphs before a provider
        # request is made.
        validate_graph(graph["nodes"], graph["edges"])

        parent_uris: list[str] = []
        parent_artifact_ids: list[str] = []
        parent_texts: list[str] = []
        for edge in graph["edges"]:
            if edge.get("to") != node_id:
                continue
            parent = next(
                (n for n in graph["nodes"] if n.get("id") == edge.get("from")),
                None,
            )
            if parent is None:
                continue
            if parent.get("kind") == "text":
                parent_text = str(
                    parent.get("content")
                    if parent.get("content") is not None
                    else parent.get("prompt") or ""
                ).strip()
                if parent_text:
                    parent_texts.append(parent_text)
            selected_variant_id = str(parent.get("selectedVariantId") or "")
            selected_variant = next(
                (
                    item
                    for item in parent.get("variants") or []
                    if isinstance(item, dict)
                    and str(item.get("id") or "") == selected_variant_id
                ),
                None,
            )
            selected_remote = (selected_variant or {}).get("remoteUrl")
            selected_output = (selected_variant or {}).get("outputUri")
            if selected_remote:
                parent_uris.append(str(selected_remote))
            elif selected_output:
                parent_uris.append(str(selected_output))
            elif parent.get("remoteUrl"):
                selected_id = str(parent.get("selectedVariantId") or "")
                variants = parent.get("variants") or []
                selected_variant = next(
                    (
                        item
                        for item in variants
                        if isinstance(item, dict)
                        and str(item.get("id") or "") == selected_id
                    ),
                    None,
                )
                parent_uris.append(
                    str(
                        (selected_variant or {}).get("remoteUrl")
                        or parent["remoteUrl"]
                    )
                )
            elif parent.get("outputUri"):
                selected_id = str(parent.get("selectedVariantId") or "")
                variants = parent.get("variants") or []
                selected_variant = next(
                    (
                        item
                        for item in variants
                        if isinstance(item, dict)
                        and str(item.get("id") or "") == selected_id
                    ),
                    None,
                )
                parent_uris.append(
                    str(
                        (selected_variant or {}).get("outputUri")
                        or parent["outputUri"]
                    )
                )
            selected_artifact_id = (selected_variant or {}).get("artifactId")
            artifact_ids = (
                [selected_artifact_id]
                if selected_artifact_id
                else parent.get("artifactIds") or []
            )
            for aid in artifact_ids:
                parent_artifact_ids.append(str(aid))
                try:
                    au = uuid.UUID(str(aid))
                except ValueError:
                    continue
                from boombuble.db.models import Artifact

                art = await self.session.get(Artifact, au)
                if art is not None and art.uri and art.uri not in parent_uris:
                    parent_uris.append(art.uri)
        for uri in node.get("referenceUris") or []:
            if uri and uri not in parent_uris:
                parent_uris.append(str(uri))

        brief = dict(self.product_brief or {})
        version = int(self.version or 1)
        node_content = str(
            node.get("content")
            if node.get("content") is not None
            else node.get("prompt") or ""
        ).strip()
        node_prompt = str(node.get("prompt") or "").strip()
        # TTS / text consumers: inherit upstream text when local prompt is empty.
        if not node_prompt and parent_texts and kind in ("tts", "gen_image", "gen_video"):
            node_prompt = parent_texts[0]

        video_mode = node.get("videoMode") if kind == "gen_video" else None
        character_parent_count = 0
        if kind == "gen_video":
            character_parent_count = sum(
                1
                for edge in graph["edges"]
                if edge.get("to") == node_id
                and any(
                    candidate.get("id") == edge.get("from")
                    and candidate.get("kind") == "gen_image"
                    and (
                        candidate.get("referenceRole") == "character"
                        or looks_like_character_reference(
                            candidate.get("title"), candidate.get("prompt")
                        )
                    )
                    for candidate in graph["nodes"]
                )
            )
            if character_parent_count >= 2 and video_mode in (
                None,
                "",
                "first_frame",
            ):
                video_mode = "reference"

        capability = {
            "gen_image": "image",
            "gen_video": "video",
            "tts": "tts",
            "text": "llm",
        }[kind]
        runtime_provider = provider_runtime_snapshot()[capability]
        effective_provider = (
            str(node.get("modelProvider") or "").strip()
            if kind in ("gen_image", "gen_video")
            else str(node.get("provider") or "").strip()
        ) or str(runtime_provider.get("provider") or "") or None
        effective_model = (
            str(node.get("model") or "").strip()
            if kind in ("gen_image", "gen_video")
            else str(node.get("voice") or "").strip()
            if kind == "tts"
            else None
        ) or str(
            self.job_meta.get(
                "image_model" if kind == "gen_image" else "video_model"
            )
            if kind in ("gen_image", "gen_video")
            else ""
        ) or str(
            effective_config(
                effective_provider or str(runtime_provider.get("provider") or ""),
                capability,
            ).get("default_model")
            or runtime_provider.get("model")
            or ""
        ) or None
        config_version = int(
            (
                get_provider_override(effective_provider or "", capability) or {}
            ).get("version")
            or runtime_provider.get("config_version")
            or 0
        )
        execution_input = execution_payload(
            kind=kind,
            prompt=node_prompt,
            content=node_content if kind == "text" else None,
            model_provider=effective_provider,
            model=effective_model,
            variant_count=int(node.get("variantCount") or 1),
            parent_uris=parent_uris,
            parent_artifact_ids=parent_artifact_ids,
            reference_uris=[str(item) for item in node.get("referenceUris") or []],
            style_lock=str(node.get("styleLock") or graph.get("styleLock") or "") or None,
            settings={
                "durationSec": node.get("durationSec") if kind == "gen_video" else None,
                "aspectRatio": node.get("aspectRatio"),
                "imageSize": node.get("imageSize"),
                "videoResolution": node.get("videoResolution"),
                "videoMode": video_mode if kind == "gen_video" else None,
                "cameraControl": node.get("cameraControl"),
                "providerConfigVersion": config_version,
            },
        )
        fingerprint = node_input_fingerprint(execution_input)
        run_snapshot = build_run_snapshot(
            fingerprint=fingerprint,
            payload=execution_input,
            provider=effective_provider,
            model=effective_model,
            config_version=config_version,
        )
        if (
            not force
            and self._node_is_complete(node)
        ):
            if not node.get("inputFingerprint"):
                # Nodes created before deterministic cache metadata existed
                # remain idempotent, but cannot claim an exact cache match.
                return {
                    "message": "节点已完成，已跳过重复执行",
                    "skipped": True,
                    "node": node,
                    **graph,
                }, []
            if node.get("inputFingerprint") != fingerprint:
                pass
            else:
                source_run = next(
                    (
                        item
                        for item in node.get("runHistory") or []
                        if isinstance(item, dict)
                        and item.get("inputFingerprint") == fingerprint
                    ),
                    None,
                )
                source_run_id = str((source_run or {}).get("id") or "") or None
                await canvas.upsert_node(
                    self.job_id,
                    {
                        "id": node_id,
                        "cacheHit": True,
                        "cacheSourceRunId": source_run_id,
                        "message": "输入未变化，已复用上次结果",
                    },
                )
                return {
                    "message": "输入未变化，已复用上次结果",
                    "skipped": True,
                    "cache_hit": True,
                    "cache_source_run_id": source_run_id,
                    "snapshot": run_snapshot,
                    "node": node,
                    **graph,
                }, []

        if kind == "text":
            out = await run_text(
                job_id=str(self.job_id),
                version=version,
                node_id=node_id,
                prompt=node_content,
            )
        elif kind == "gen_image":
            out = await run_gen_image(
                job_id=str(self.job_id),
                version=version,
                node_id=node_id,
                prompt=node_prompt,
                parent_uris=parent_uris,
                product_brief=brief,
                image_model=effective_model,
                image_provider=effective_provider,
                aspect_ratio=node.get("aspectRatio"),
                image_size=node.get("imageSize"),
                style_lock=node.get("styleLock"),
                camera_control=node.get("cameraControl"),
                variant_count=node.get("variantCount") or 1,
            )
        elif kind == "gen_video":
            out = await run_gen_video(
                job_id=str(self.job_id),
                version=version,
                node_id=node_id,
                prompt=node_prompt,
                parent_uris=parent_uris,
                product_brief=brief,
                video_model=effective_model,
                video_provider=effective_provider,
                duration_sec=node.get("durationSec"),
                aspect_ratio=node.get("aspectRatio"),
                resolution=node.get("videoResolution"),
                mode=video_mode,
                style_lock=node.get("styleLock"),
                required_reference_count=character_parent_count,
                camera_control=node.get("cameraControl"),
                variant_count=node.get("variantCount") or 1,
            )
        else:
            out = await run_gen_tts(
                job_id=str(self.job_id),
                version=version,
                node_id=node_id,
                prompt=node_prompt,
                provider=effective_provider,
                voice=effective_model,
            )

        # 写回节点状态（产物 uri 供下游节点消费）
        image = out.get("image") if isinstance(out.get("image"), dict) else {}
        clips = out.get("clips") or []
        audio = out.get("audio") if isinstance(out.get("audio"), dict) else {}
        output_uri = (
            out.get("primary_video_uri") or image.get("local_uri") or audio.get("local_uri")
        )
        remote_url = (
            (clips[0].get("remote_url") if clips else None)
            or image.get("remote_url")
            or audio.get("remote_url")
        )
        variants = out.get("variants") or out.get("images") or clips
        selected_variant_id = str(
            out.get("selected_variant_id")
            or (variants[0].get("id") if variants and isinstance(variants[0], dict) else "")
            or ""
        )
        selected_variant = next(
            (
                item
                for item in variants
                if isinstance(item, dict)
                and str(item.get("id") or "") == selected_variant_id
            ),
            variants[0] if variants else {},
        )
        selected_output_uri = str(
            selected_variant.get("local_uri")
            or out.get("primary_video_uri")
            or image.get("local_uri")
            or audio.get("local_uri")
            or ""
        )
        selected_remote_url = str(selected_variant.get("remote_url") or remote_url or "") or None
        persisted_variants = [
            {
                "id": str(item.get("id") or ""),
                "status": "success",
                "outputUri": item.get("local_uri"),
                "remoteUrl": item.get("remote_url"),
                "previewKind": (
                    "video"
                    if kind == "gen_video"
                    else "image"
                    if kind == "gen_image"
                    else "audio"
                    if kind == "tts"
                    else None
                ),
            }
            for item in variants
            if isinstance(item, dict) and item.get("id")
        ]
        history = append_run_history(
            node.get("runHistory"),
            status="success",
            input_fingerprint=fingerprint,
            provider=effective_provider,
            model=effective_model,
            config_version=config_version,
            message=str(out.get("message") or ""),
            variants=persisted_variants,
            selected_variant_id=selected_variant_id or None,
            output_uri=selected_output_uri or None,
            remote_url=selected_remote_url,
            preview_kind={
                "gen_image": "image",
                "gen_video": "video",
                "tts": "audio",
            }.get(kind),
            content=str(out.get("text") or "") or None,
            snapshot=run_snapshot,
        )
        patch: dict[str, Any] = {
            # This is a merge update of the node selected by the Agent.  If
            # the id is omitted CanvasService treats the status/output patch
            # as a new node, leaving the original node idle and rendering the
            # generated media on a duplicate card.
            "id": node_id,
            "kind": kind,
            "status": "success",
            "message": str(out.get("message") or ""),
            "variantCount": int(node.get("variantCount") or 1),
            "selectedVariantId": selected_variant_id or None,
            "variants": persisted_variants,
            "inputFingerprint": fingerprint,
            "cacheHit": False,
            "cacheSourceRunId": None,
            "runHistory": history,
        }
        if kind == "text":
            # Text body is the actual readable result. Keep prompt separate so
            # an Agent's processing instruction cannot replace the breakdown.
            if out.get("text"):
                patch["content"] = str(out["text"])
        else:
            patch["outputUri"] = selected_output_uri or output_uri
            # Keep previews reloadable after provider-signed URLs expire.
            patch["previewUrl"] = selected_output_uri or output_uri or selected_remote_url
            patch["previewKind"] = {
                "gen_image": "image",
                "gen_video": "video",
                "tts": "audio",
            }[kind]
            if selected_remote_url:
                patch["remoteUrl"] = selected_remote_url
        graph = await canvas.upsert_node(self.job_id, patch)
        return {
            **{k: v for k, v in out.items() if k != "artifacts"},
            **graph,
        }, out.get("artifacts") or []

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
