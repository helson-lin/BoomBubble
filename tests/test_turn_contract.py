from boombuble.agents.turn_contract import (
    SCRIPT_BREAKDOWN_GUIDANCE,
    GoalSpec,
    apply_goal_spec,
    compile_turn_contract,
    infer_request_kind,
    parse_explicit_aspect_ratio,
    resolved_turn_request,
    wants_image_generation,
    wants_new_image,
)


def test_parse_explicit_aspect_ratio_accepts_orientation_words():
    assert parse_explicit_aspect_ratio("生成一张竖图") == "9:16"
    assert parse_explicit_aspect_ratio("来张 1:1 产品图") == "1:1"
    assert parse_explicit_aspect_ratio("同时要 1:1 和 16:9") is None


def test_wants_new_image_does_not_treat_continue_or_analyze_as_create():
    assert wants_new_image(mode="execute", message="为五个角色分别生成角色设定图") is True
    assert wants_new_image(mode="execute", message="继续生成，但先确认费用") is False
    assert wants_new_image(mode="analyze", message="生成一张图") is False


def test_compile_turn_contract_requires_ratio_only_for_new_images():
    missing = compile_turn_contract(
        execution_mode="execute",
        conversation=[{"role": "user", "content": "生成一张产品海报"}],
    )
    assert "aspect_ratio" in missing.missing

    confirmed = compile_turn_contract(
        execution_mode="execute",
        conversation=[{"role": "user", "content": "生成一张 16:9 产品海报"}],
    )
    assert confirmed.aspect_ratio == "16:9"
    assert confirmed.missing == ()

    analyze = compile_turn_contract(
        execution_mode="analyze",
        conversation=[{"role": "user", "content": "分析这张图"}],
    )
    assert analyze.missing == ()


def test_ratio_clarification_keeps_the_active_character_sheet_goal():
    conversation = [
        {"role": "user", "content": "帮我生成角色设定卡"},
        {
            "role": "assistant",
            "content": "角色设定图（每个角色一张）用什么比例？",
        },
        {"role": "user", "content": "9:16 竖图"},
    ]

    assert resolved_turn_request(conversation) == "帮我生成角色设定卡"
    contract = compile_turn_contract(
        execution_mode="execute",
        conversation=conversation,
    )

    assert contract.goal == "帮我生成角色设定卡"
    assert contract.request_kind == "character_sheet"
    assert contract.units == "per_character"
    assert contract.aspect_ratio == "9:16"
    assert contract.missing == ()


def test_ratio_message_does_not_reuse_an_unrelated_old_goal():
    conversation = [
        {"role": "user", "content": "帮我生成角色设定卡"},
        {"role": "assistant", "content": "好的，已经完成。"},
        {"role": "user", "content": "9:16 竖图"},
    ]

    assert resolved_turn_request(conversation) == "9:16 竖图"


def test_revision_feedback_keeps_the_active_script_goal():
    conversation = [
        {"role": "user", "content": "我需要的是猫狗之间玩耍的剧本，日常搞笑"},
        {"role": "assistant", "content": "好的，这是第一版剧本。"},
        {"role": "user", "content": "我不满意，重新设计，节奏更快一点"},
    ]

    resolved = resolved_turn_request(conversation)

    assert "猫狗之间玩耍的剧本，日常搞笑" in resolved
    assert "重新设计" in resolved
    assert compile_turn_contract(
        execution_mode="execute", conversation=conversation
    ).goal.startswith("我需要的是猫狗之间玩耍的剧本")


def test_character_sheet_request_is_image_not_video_or_script_cards():
    message = "帮我生成角色设定图卡片"
    assert wants_image_generation(message) is True
    assert infer_request_kind(message) == "character_sheet"
    assert infer_request_kind("帮我生成角色设定卡") == "character_sheet"
    contract = compile_turn_contract(
        execution_mode="analyze",
        conversation=[
            {"role": "assistant", "content": "视频生成未成功：gen_video 缺少参考图"},
            {"role": "user", "content": message},
        ],
    )
    assert contract.goal == message
    assert contract.request_kind == "character_sheet"
    assert contract.domain_notes == ()
    assert "修视频" in contract.instruction
    assert "切换到执行" in contract.instruction
    assert "宣传图" in contract.instruction
    assert "每个角色一个独立节点" in contract.instruction
    mixed = infer_request_kind("制作一段 16:9 产品广告：先生成首帧，再生成 5 秒视频")
    assert mixed == "mixed"


def test_goal_spec_overrides_keyword_guess_with_per_character_sheets():
    base = compile_turn_contract(
        execution_mode="execute",
        conversation=[{"role": "user", "content": "帮我生成角色设定卡"}],
    )
    spec = GoalSpec(
        summary="为剧本中的林默、陈舟各生成一张角色设定图",
        request_kind="character_sheet",
        units="per_character",
        out_of_scope=["重跑视频", "剧本宣传图"],
    )
    merged = apply_goal_spec(base, spec)
    assert merged.interpreted is True
    assert merged.goal.startswith("为剧本中的林默")
    assert merged.units == "per_character"
    assert "宣传图" in merged.instruction
    assert "重跑视频" in merged.out_of_scope


def test_goal_spec_cannot_collapse_character_sheet_into_a_poster():
    base = compile_turn_contract(
        execution_mode="execute",
        conversation=[{"role": "user", "content": "帮我生成 9:16 角色设定卡"}],
    )
    spec = GoalSpec(
        summary="生成一张 9:16 竖版宣传图，营造名画失窃案氛围",
        request_kind="image",
        units="single",
    )
    merged = apply_goal_spec(base, spec)
    assert merged.request_kind == "character_sheet"
    assert merged.units == "per_character"
    assert "不要做成宣传图" in merged.goal or "角色设定图" in merged.goal
    assert "竖版宣传图" not in merged.goal
    assert "海报" in merged.out_of_scope

    generic = apply_goal_spec(
        base,
        GoalSpec(
            summary="生成一张 9:16 竖图",
            request_kind="image",
            units="single",
        ),
    )
    assert generic.goal == base.goal
    assert generic.request_kind == "character_sheet"


def test_script_breakdown_guidance_is_injected_only_when_relevant():
    assert "多个独立的 text 节点" in SCRIPT_BREAKDOWN_GUIDANCE
    contract = compile_turn_contract(
        execution_mode="execute",
        conversation=[{"role": "user", "content": "把剧本拆成角色卡和场景卡"}],
    )
    assert SCRIPT_BREAKDOWN_GUIDANCE in contract.domain_notes
    image = compile_turn_contract(
        execution_mode="execute",
        conversation=[{"role": "user", "content": "生成一张 1:1 商品图"}],
    )
    assert image.domain_notes == ()
