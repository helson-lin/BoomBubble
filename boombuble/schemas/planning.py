"""Validated workflow plans produced by the general-purpose Agent."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from boombuble.schemas.enums import TaskName


# These are capabilities the planner may compose.  The planner task itself is
# deliberately excluded: it is always the first task and cannot depend on
# another planned capability.
PLANNABLE_TASKS: tuple[TaskName, ...] = (
    TaskName.VALIDATE_PRODUCT,
    TaskName.GENERATE_SCRIPT,
    TaskName.COMPLIANCE_REVIEW,
    TaskName.GENERATE_STORYBOARD,
    TaskName.PROCESS_ASSETS,
    TaskName.SYNTHESIZE_VOICE,
    TaskName.COMPOSE_VIDEO,
    TaskName.QA_CHECK,
    TaskName.GENERATE_VARIANTS,
)

# Generic plan steps are intentionally conceptual until a matching capability
# is registered. They let the Agent explain a useful process for domains that
# are not yet backed by the video-production workers.
GENERAL_PLAN_STEPS: tuple[str, ...] = (
    "understand_request",
    "gather_context",
    "research",
    "create",
    "review",
    "deliver",
)

VIDEO_INTENTS = {
    "product_video",
    "video_marketing",
    "marketing_video",
    "short_video",
}

REQUIRED_TASKS: tuple[TaskName, ...] = (
    TaskName.VALIDATE_PRODUCT,
    TaskName.GENERATE_SCRIPT,
    TaskName.COMPLIANCE_REVIEW,
    TaskName.GENERATE_STORYBOARD,
    TaskName.PROCESS_ASSETS,
    TaskName.COMPOSE_VIDEO,
    TaskName.QA_CHECK,
)


class WorkflowNode(BaseModel):
    """One executable capability and its upstream dependencies."""

    task_name: str
    depends_on: list[str] = Field(default_factory=list)
    reason: str = ""


class WorkflowPlan(BaseModel):
    """The planner contract persisted in ``video_jobs.metadata``.

    ``nodes`` can contain either executable registered capabilities or generic
    conceptual steps. The latter are shown on the canvas but are not enqueued
    until a matching capability agent exists.
    """

    version: int = Field(default=1, ge=1)
    # Keep the legacy default so old planner responses remain video-compatible.
    intent_type: str = "product_video"
    goal_summary: str = ""
    needs_input: bool = False
    clarifying_questions: list[str] = Field(default_factory=list, max_length=5)
    rationale: str = ""
    nodes: list[WorkflowNode] = Field(default_factory=list, max_length=20)


def default_workflow_plan(
    *, tts_enabled: bool = False, variant_count: int = 1
) -> WorkflowPlan:
    """Safe fallback plan used when the planner is unavailable or invalid."""

    nodes = [
        WorkflowNode(task_name=TaskName.VALIDATE_PRODUCT.value),
        WorkflowNode(task_name=TaskName.GENERATE_SCRIPT.value),
        WorkflowNode(task_name=TaskName.COMPLIANCE_REVIEW.value),
        WorkflowNode(task_name=TaskName.GENERATE_STORYBOARD.value),
        WorkflowNode(task_name=TaskName.PROCESS_ASSETS.value),
    ]
    if tts_enabled:
        nodes.append(WorkflowNode(task_name=TaskName.SYNTHESIZE_VOICE.value))
    nodes.extend(
        [
            WorkflowNode(task_name=TaskName.COMPOSE_VIDEO.value),
            WorkflowNode(task_name=TaskName.QA_CHECK.value),
        ]
    )
    if variant_count > 1:
        nodes.append(WorkflowNode(task_name=TaskName.GENERATE_VARIANTS.value))
    return normalize_workflow_plan(
        WorkflowPlan(
            intent_type="product_video",
            goal_summary="生成商品营销短视频",
            rationale="使用商品营销视频的安全默认能力组合。",
            nodes=nodes,
        ),
        tts_enabled=tts_enabled,
        variant_count=variant_count,
    )


def default_general_workflow_plan(goal_summary: str = "") -> WorkflowPlan:
    """Fallback plan for a non-video request when the LLM is unavailable."""

    return _normalize_general_plan(
        WorkflowPlan(
            intent_type="general",
            goal_summary=goal_summary,
            rationale="使用通用任务的安全默认流程。",
            nodes=[
                WorkflowNode(task_name="understand_request"),
                WorkflowNode(task_name="create", depends_on=["understand_request"]),
                WorkflowNode(task_name="review", depends_on=["create"]),
                WorkflowNode(task_name="deliver", depends_on=["review"]),
            ],
        )
    )


def normalize_workflow_plan(
    plan: WorkflowPlan | dict[str, Any],
    *,
    tts_enabled: bool = False,
    variant_count: int = 1,
) -> WorkflowPlan:
    """Constrain an LLM proposal to known capabilities and a valid DAG.

    The model chooses the useful capabilities, but the server owns safety:
    required stages are restored, unknown nodes are dropped, dependencies are
    filtered, and a deterministic default ordering prevents cycles.
    """

    candidate = plan if isinstance(plan, WorkflowPlan) else WorkflowPlan.model_validate(plan)
    if candidate.needs_input:
        return WorkflowPlan(
            version=candidate.version,
            intent_type=candidate.intent_type or "general",
            goal_summary=candidate.goal_summary,
            needs_input=True,
            clarifying_questions=[
                question.strip()
                for question in candidate.clarifying_questions
                if question.strip()
            ][:5],
            rationale=candidate.rationale or "Agent 需要少量补充信息后才能继续规划。",
            nodes=[],
        )

    if candidate.intent_type not in VIDEO_INTENTS:
        return _normalize_general_plan(candidate)

    allowed = {task.value for task in PLANNABLE_TASKS}
    required = {task.value for task in REQUIRED_TASKS}
    selected = {
        node.task_name.strip()
        for node in candidate.nodes
        if node.task_name.strip() in allowed
    }
    selected.update(required)
    if tts_enabled:
        selected.add(TaskName.SYNTHESIZE_VOICE.value)
    if variant_count > 1:
        selected.add(TaskName.GENERATE_VARIANTS.value)

    by_name = {node.task_name.strip(): node for node in candidate.nodes}
    default_deps: dict[str, list[str]] = {
        TaskName.VALIDATE_PRODUCT.value: [],
        TaskName.GENERATE_SCRIPT.value: [TaskName.VALIDATE_PRODUCT.value],
        TaskName.COMPLIANCE_REVIEW.value: [TaskName.GENERATE_SCRIPT.value],
        TaskName.GENERATE_STORYBOARD.value: [TaskName.COMPLIANCE_REVIEW.value],
        TaskName.PROCESS_ASSETS.value: [TaskName.GENERATE_STORYBOARD.value],
        TaskName.SYNTHESIZE_VOICE.value: [TaskName.GENERATE_STORYBOARD.value],
        TaskName.COMPOSE_VIDEO.value: [TaskName.PROCESS_ASSETS.value],
        TaskName.QA_CHECK.value: [TaskName.COMPOSE_VIDEO.value],
        TaskName.GENERATE_VARIANTS.value: [TaskName.QA_CHECK.value],
    }
    if tts_enabled:
        default_deps[TaskName.COMPOSE_VIDEO.value] = [
            TaskName.PROCESS_ASSETS.value,
            TaskName.SYNTHESIZE_VOICE.value,
        ]

    # Stable canonical order makes the plan readable and deterministic while
    # still allowing the planner to omit optional capabilities.
    nodes: list[WorkflowNode] = []
    for task in PLANNABLE_TASKS:
        name = task.value
        if name not in selected:
            continue
        proposed = by_name.get(name)
        proposed_deps = proposed.depends_on if proposed else []
        deps = [dep for dep in proposed_deps if dep in selected and dep != name]
        if not deps:
            deps = [dep for dep in default_deps[name] if dep in selected]
        # Required dependencies cannot be removed by an invalid model plan.
        for dep in default_deps[name]:
            if dep in selected and dep not in deps:
                deps.append(dep)
        nodes.append(
            WorkflowNode(
                task_name=name,
                depends_on=list(dict.fromkeys(deps)),
                reason=proposed.reason if proposed else "默认能力",
            )
        )

    normalized = WorkflowPlan(
        version=candidate.version,
        intent_type="product_video",
        goal_summary=candidate.goal_summary or "生成商品营销短视频",
        rationale=candidate.rationale or "Agent 根据商品 Brief 规划节点流程。",
        nodes=nodes,
    )
    if not _is_acyclic(normalized):
        return default_workflow_plan(
            tts_enabled=tts_enabled,
            variant_count=variant_count,
        )
    return normalized


def _normalize_general_plan(candidate: WorkflowPlan) -> WorkflowPlan:
    """Keep non-video plans generic without pretending they are video jobs."""

    allowed = set(GENERAL_PLAN_STEPS)
    selected = {
        node.task_name.strip()
        for node in candidate.nodes
        if node.task_name.strip() in allowed
    }
    if not selected:
        selected = {"understand_request", "create", "review", "deliver"}

    by_name = {node.task_name.strip(): node for node in candidate.nodes}
    default_deps: dict[str, list[str]] = {
        "understand_request": [],
        "gather_context": ["understand_request"],
        "research": ["gather_context"],
        "create": ["understand_request"],
        "review": ["create"],
        "deliver": ["review"],
    }
    nodes: list[WorkflowNode] = []
    for name in GENERAL_PLAN_STEPS:
        if name not in selected:
            continue
        proposed = by_name.get(name)
        deps = [dep for dep in (proposed.depends_on if proposed else []) if dep in selected]
        if not deps:
            deps = [dep for dep in default_deps[name] if dep in selected]
        nodes.append(
            WorkflowNode(
                task_name=name,
                depends_on=list(dict.fromkeys(deps)),
                reason=proposed.reason if proposed else "Agent 根据任务目标选择",
            )
        )

    normalized = WorkflowPlan(
        version=candidate.version,
        intent_type=candidate.intent_type or "general",
        goal_summary=candidate.goal_summary,
        rationale=candidate.rationale or "Agent 根据用户目标设计通用任务流程。",
        nodes=nodes,
    )
    return normalized if _is_acyclic(normalized) else WorkflowPlan(
        intent_type=candidate.intent_type or "general",
        goal_summary=candidate.goal_summary,
        rationale="使用通用任务安全流程。",
        nodes=[
            WorkflowNode(task_name="understand_request"),
            WorkflowNode(task_name="create", depends_on=["understand_request"]),
            WorkflowNode(task_name="review", depends_on=["create"]),
            WorkflowNode(task_name="deliver", depends_on=["review"]),
        ],
    )


def _is_acyclic(plan: WorkflowPlan) -> bool:
    """Guard the executor from a model-produced dependency cycle."""

    deps = {node.task_name: set(node.depends_on) for node in plan.nodes}
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(name: str) -> bool:
        if name in visiting:
            return False
        if name in visited:
            return True
        visiting.add(name)
        if any(not visit(dep) for dep in deps.get(name, ())):
            return False
        visiting.remove(name)
        visited.add(name)
        return True

    return all(visit(name) for name in deps)
