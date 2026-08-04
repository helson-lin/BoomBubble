"""Explicit MVP DAG — linear with one parallel fan-out."""

from __future__ import annotations

from boombuble.schemas.enums import JobStatus, TaskName

# Ordered pipeline. Parallel group runs after storyboard.
DAG_STEPS: list[TaskName | tuple[TaskName, ...]] = [
    TaskName.VALIDATE_PRODUCT,
    TaskName.GENERATE_SCRIPT,
    TaskName.COMPLIANCE_REVIEW,
    TaskName.GENERATE_STORYBOARD,
    (TaskName.PROCESS_ASSETS, TaskName.SYNTHESIZE_VOICE),
    TaskName.COMPOSE_VIDEO,
    TaskName.QA_CHECK,
    TaskName.GENERATE_VARIANTS,
]

TASK_TO_STATUS: dict[TaskName, JobStatus] = {
    TaskName.PLAN_WORKFLOW: JobStatus.PLANNING,
    TaskName.VALIDATE_PRODUCT: JobStatus.VALIDATING,
    TaskName.GENERATE_SCRIPT: JobStatus.SCRIPTING,
    TaskName.COMPLIANCE_REVIEW: JobStatus.SCRIPTING,
    TaskName.GENERATE_STORYBOARD: JobStatus.STORYBOARDING,
    TaskName.PROCESS_ASSETS: JobStatus.ASSET_PROCESSING,
    TaskName.SYNTHESIZE_VOICE: JobStatus.VOICE_SYNTHESIS,
    TaskName.COMPOSE_VIDEO: JobStatus.VIDEO_RENDERING,
    TaskName.QA_CHECK: JobStatus.QA_CHECKING,
    TaskName.GENERATE_VARIANTS: JobStatus.EXPERIMENTING,
}

AGENT_FOR_TASK: dict[TaskName, str] = {
    TaskName.PLAN_WORKFLOW: "workflow_planner",
    TaskName.VALIDATE_PRODUCT: "product_validator",
    TaskName.GENERATE_SCRIPT: "script_agent",
    TaskName.COMPLIANCE_REVIEW: "compliance_agent",
    TaskName.GENERATE_STORYBOARD: "storyboard_agent",
    TaskName.PROCESS_ASSETS: "asset_agent",
    TaskName.SYNTHESIZE_VOICE: "voice_agent",
    TaskName.COMPOSE_VIDEO: "render_agent",
    TaskName.QA_CHECK: "qa_agent",
    TaskName.GENERATE_VARIANTS: "experiment_agent",
}


def agent_for_task(task: TaskName) -> str:
    return AGENT_FOR_TASK[task]


def expand_step(step: TaskName | tuple[TaskName, ...]) -> list[TaskName]:
    if isinstance(step, tuple):
        return list(step)
    return [step]


def all_task_names() -> list[TaskName]:
    names: list[TaskName] = []
    for step in DAG_STEPS:
        names.extend(expand_step(step))
    return names


def next_tasks_after(completed: TaskName) -> list[TaskName]:
    """Return tasks that become runnable once `completed` finishes (same step siblings ignored)."""
    for i, step in enumerate(DAG_STEPS):
        tasks = expand_step(step)
        if completed not in tasks:
            continue
        # still waiting on siblings in parallel group
        # caller must check all siblings success before advancing
        if i + 1 >= len(DAG_STEPS):
            return []
        return expand_step(DAG_STEPS[i + 1])
    return []


def first_tasks() -> list[TaskName]:
    return expand_step(DAG_STEPS[0])


def step_index_for(task: TaskName) -> int:
    for i, step in enumerate(DAG_STEPS):
        if task in expand_step(step):
            return i
    raise KeyError(task)


def parallel_siblings(task: TaskName) -> list[TaskName]:
    for step in DAG_STEPS:
        tasks = expand_step(step)
        if task in tasks:
            return tasks
    return [task]
