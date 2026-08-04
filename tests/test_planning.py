from boombuble.schemas.planning import (
    WorkflowPlan,
    default_workflow_plan,
    normalize_workflow_plan,
)
from boombuble.prompts.templates import PLANNER_USER
from boombuble.schemas.api import CreateVideoJobRequest


def test_default_plan_contains_required_stages_and_optional_variants():
    plan = default_workflow_plan(tts_enabled=False, variant_count=3)
    names = [node.task_name for node in plan.nodes]

    assert names == [
        "validate_product",
        "generate_script",
        "compliance_review",
        "generate_storyboard",
        "process_assets",
        "compose_video",
        "qa_check",
        "generate_variants",
    ]
    assert "synthesize_voice" not in names
    assert plan.nodes[-1].depends_on == ["qa_check"]


def test_normalize_plan_restores_required_dependencies_and_filters_unknown_nodes():
    plan = normalize_workflow_plan(
        WorkflowPlan(
            rationale="模型建议跳过合规",
            nodes=[
                {"task_name": "validate_product"},
                {"task_name": "generate_script", "depends_on": []},
                {"task_name": "compose_video", "depends_on": ["unknown"]},
                {"task_name": "not_a_capability"},
            ],
        ),
        tts_enabled=True,
        variant_count=1,
    )
    by_name = {node.task_name: node for node in plan.nodes}

    assert "not_a_capability" not in by_name
    assert "compliance_review" in by_name
    assert by_name["generate_script"].depends_on == ["validate_product"]
    assert by_name["compose_video"].depends_on == [
        "process_assets",
        "synthesize_voice",
    ]


def test_normalize_plan_falls_back_when_model_returns_a_cycle():
    plan = normalize_workflow_plan(
        WorkflowPlan(
            nodes=[
                {"task_name": "validate_product", "depends_on": ["qa_check"]},
                {"task_name": "qa_check", "depends_on": ["validate_product"]},
            ]
        )
    )
    by_name = {node.task_name: node for node in plan.nodes}

    assert by_name["validate_product"].depends_on == []
    assert by_name["qa_check"].depends_on == ["compose_video"]


def test_general_plan_does_not_inherit_product_video_nodes():
    plan = normalize_workflow_plan(
        WorkflowPlan(
            intent_type="writing",
            goal_summary="整理会议纪要",
            nodes=[
                {"task_name": "understand_request"},
                {"task_name": "create", "depends_on": ["understand_request"]},
                {"task_name": "review", "depends_on": ["create"]},
                {"task_name": "deliver", "depends_on": ["review"]},
            ],
        )
    )

    names = [node.task_name for node in plan.nodes]
    assert plan.intent_type == "writing"
    assert names == ["understand_request", "create", "review", "deliver"]
    assert "validate_product" not in names


def test_planner_can_pause_for_clarification_without_nodes():
    plan = normalize_workflow_plan(
        WorkflowPlan(
            intent_type="general",
            goal_summary="制作一个方案",
            needs_input=True,
            clarifying_questions=["目标用户是谁？", "最终需要什么格式？"],
            nodes=[],
        )
    )

    assert plan.needs_input is True
    assert plan.nodes == []
    assert len(plan.clarifying_questions) == 2


def test_agent_message_is_validated_and_injected_into_planner_prompt():
    request = CreateVideoJobRequest(
        product={"product_id": "sku_1", "product_name": "便携路由器"},
        agent_message="做 20 秒抖音视频，前三秒突出出差带宽不够",
    )

    prompt = PLANNER_USER.format(
        platform=request.platform,
        duration_sec=request.duration_sec or 20,
        variant_count=request.variant_count,
        tts_enabled="否",
        agent_message=request.agent_message,
        conversation="[]",
        product_json="{}",
    )

    assert request.agent_message in prompt


def test_general_agent_request_does_not_require_product_brief():
    request = CreateVideoJobRequest(agent_message="帮我把会议记录整理成行动项")

    assert request.product is None
    assert request.platform is None
