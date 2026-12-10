from boombuble.agents.planner_agent import (
    _is_prompt_design_request,
    _looks_like_product_video_request,
    _prompt_design_plan,
)
from boombuble.prompts.templates import PLANNER_USER
from boombuble.schemas.api import CreateVideoJobRequest
from boombuble.schemas.planning import (
    PromptDesignTurn,
    WorkflowPlan,
    default_drama_workflow_plan,
    default_workflow_plan,
    normalize_workflow_plan,
)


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
    assert names == ["understand_request", "create", "review"]
    assert "validate_product" not in names


def test_planner_can_pause_for_clarification_without_nodes():
    plan = normalize_workflow_plan(
        WorkflowPlan(
            intent_type="general",
            goal_summary="制作一个方案",
            needs_input=True,
            clarifying_questions=["目标用户是谁？", "最终需要什么格式？"],
            clarifying_options=["面向普通消费者", "面向专业用户", "暂不限定"],
            nodes=[],
        )
    )

    assert plan.needs_input is True
    assert plan.interaction_mode == "clarify"
    assert plan.nodes == []
    assert plan.clarifying_questions == ["目标用户是谁？"]
    assert plan.clarifying_options == ["面向普通消费者", "面向专业用户", "暂不限定"]


def test_simple_general_request_stays_a_direct_action():
    plan = normalize_workflow_plan(
        WorkflowPlan(
            interaction_mode="direct",
            intent_type="image_generation",
            goal_summary="生成一张雨夜街景",
            nodes=[{"task_name": "create"}],
        )
    )

    assert plan.interaction_mode == "direct"
    assert [node.task_name for node in plan.nodes] == ["create"]


def test_clarifying_question_gets_safe_default_choices_when_model_omits_them():
    plan = normalize_workflow_plan(
        WorkflowPlan(
            interaction_mode="clarify",
            intent_type="prompt_design",
            goal_summary="设计图片提示词",
            needs_input=True,
            clarifying_questions=["你希望画面采用什么风格？"],
        )
    )

    assert plan.clarifying_questions == ["你希望画面采用什么风格？"]
    assert plan.clarifying_options == ["由 Agent 推荐", "使用常见默认值"]


def test_advice_request_can_respond_without_a_workflow():
    plan = normalize_workflow_plan(
        WorkflowPlan(
            interaction_mode="respond",
            intent_type="design",
            goal_summary="分析参考图的视觉风格",
            response_text="画面以低饱和冷色和硬光为主，适合延续电影感构图。",
            nodes=[],
        )
    )

    assert plan.interaction_mode == "respond"
    assert plan.nodes == []
    assert "低饱和冷色" in plan.response_text


def test_prompt_design_turn_never_creates_canvas_nodes():
    asking = _prompt_design_plan(
        PromptDesignTurn(
            goal_summary="设计角色图片提示词",
            needs_input=True,
            question="你希望采用哪种视觉风格？",
            options=["写实摄影", "日系动画", "电影概念图"],
        )
    )
    delivered = _prompt_design_plan(
        PromptDesignTurn(
            goal_summary="设计角色图片提示词",
            needs_input=False,
            final_prompt="年轻男性角色站在健身房内，日系动画风格，柔和顶光，16:9。",
        )
    )

    assert asking.intent_type == "prompt_design"
    assert asking.interaction_mode == "clarify"
    assert asking.nodes == []
    assert delivered.interaction_mode == "respond"
    assert delivered.nodes == []
    assert "健身房" in delivered.response_text


def test_prompt_design_goal_persists_across_answers_until_delivery():
    conversation = [
        {"role": "user", "content": "帮我设计一个提示词"},
        {"role": "user", "content": "生成图片，保持同款角色，宫崎骏动画风格"},
    ]

    assert _is_prompt_design_request(conversation, {}) is True
    assert (
        _is_prompt_design_request(
            [*conversation, {"role": "user", "content": "现在生成图片"}],
            {"agent_intent": "prompt_design", "agent_interaction": "respond"},
        )
        is False
    )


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


def test_direct_image_action_is_a_valid_agent_request():
    request = CreateVideoJobRequest(
        agent_message="生成一张图片：男性，22 岁，少年感",
        agent_action="gen_image",
        work_mode="agent",
    )

    assert request.agent_action == "gen_image"
    assert request.work_mode == "agent"


def test_plain_video_request_does_not_fall_back_to_marketing_pipeline():
    assert _looks_like_product_video_request("生成一段雨夜城市视频", {}) is False
    assert _looks_like_product_video_request("为这个商品制作带货视频", {}) is True
    assert (
        _looks_like_product_video_request(
            "制作一段视频",
            {"product_name": "便携路由器", "selling_points": ["轻便"]},
        )
        is True
    )


def test_drama_plan_uses_script_breakdown_not_ad_pipeline():
    plan = default_drama_workflow_plan(tts_enabled=True, variant_count=1)
    names = [node.task_name for node in plan.nodes]

    assert names == [
        "breakdown_script",
        "generate_storyboard",
        "process_assets",
        "synthesize_voice",
        "compose_video",
        "qa_check",
    ]
    assert "validate_product" not in names
    assert "compliance_review" not in names
    # Storyboard consumes the breakdown; compose consumes assets + voice.
    storyboard = next(n for n in plan.nodes if n.task_name == "generate_storyboard")
    assert storyboard.depends_on == ["breakdown_script"]
    compose = next(n for n in plan.nodes if n.task_name == "compose_video")
    assert set(compose.depends_on) == {"process_assets", "synthesize_voice"}


def test_normalize_drama_plan_keeps_breakdown_chain_and_drops_ad_stages():
    plan = normalize_workflow_plan(
        WorkflowPlan(
            intent_type="drama",
            goal_summary="把这段剧情拍成短剧",
            nodes=[
                {"task_name": "breakdown_script"},
                {"task_name": "generate_storyboard", "depends_on": ["breakdown_script"]},
                {"task_name": "compose_video", "depends_on": ["process_assets"]},
                {"task_name": "validate_product"},
            ],
        ),
        tts_enabled=False,
        variant_count=1,
    )
    names = [node.task_name for node in plan.nodes]

    assert plan.intent_type == "drama"
    assert "validate_product" not in names
    assert names[0] == "breakdown_script"
    assert "generate_storyboard" in names
    assert "compose_video" in names
    assert "qa_check" in names  # required stage restored
