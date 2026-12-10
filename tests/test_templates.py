from boombuble.templates import (
    instantiate_master_prompt,
    instantiate_storyboard_shots,
    list_templates,
    resolve_template,
    resolve_template_id,
)


def test_list_templates_has_core_ids():
    ids = {t["id"] for t in list_templates()}
    assert "faceless_ugc" in ids
    assert "gadget_demo" in ids
    assert "problem_solution" in ids
    assert len(ids) >= 10
    # Path B: every template exposes a free-canvas master prompt
    for t in list_templates():
        assert t.get("master_prompt_en"), t["id"]


def test_resolve_template_id_category_and_alias():
    assert resolve_template_id({"style": "ugc"}) == "faceless_ugc"
    assert resolve_template_id({"template_id": "gadget_demo"}) == "gadget_demo"
    assert resolve_template_id({"category": "router"}) == "gadget_demo"


def test_instantiate_master_prompt_path_b():
    """Free-canvas Path B: single filled prompt, no storyboard requirement."""
    out = instantiate_master_prompt(
        {
            "product_name": "Cudy TR3000",
            "pain_points": ["信号差"],
            "selling_points": ["全屋覆盖"],
        },
        template_id="gadget_demo",
    )
    assert out["template_id"] == "gadget_demo"
    assert out["aspect_ratio"] == "9:16"
    assert "Cudy TR3000" in out["prompt"]
    assert "信号差" in out["prompt"]
    assert "[" not in out["prompt"] or "product" not in out["prompt"].lower()


def test_instantiate_storyboard_from_template():
    brief = {
        "product_name": "Cudy TR3000",
        "pain_points": ["信号差"],
        "selling_points": ["全屋覆盖"],
        "template_id": "gadget_demo",
        "hook_type": "problem",
        "duration_sec": 20,
    }
    spec = resolve_template(brief)
    assert spec["template_id"] == "gadget_demo"
    assert "信号" in spec["hook_line"] or "痛" in spec["hook_line"] or "信号差" in spec["hook_line"]
    assert "Cudy" in (spec.get("master_prompt") or "")

    script = {
        "hooks": [spec["hook_line"]],
        "main_script": [
            {"start": 0, "end": 3, "text": spec["hook_line"]},
            {"start": 3, "end": 10, "text": "插上就能用"},
            {"start": 10, "end": 20, "text": "点下方了解"},
        ],
        "cta": "点下方了解",
    }
    shots = instantiate_storyboard_shots(
        spec,
        duration_sec=20,
        script=script,
        image_labels=["p1", "p2", "p3"],
    )
    assert len(shots) == len(spec["shots"])
    assert shots[0]["start"] == 0
    assert shots[-1]["end"] == 20
    assert shots[-1]["visual_type"] == "cta_card"
    assert all(s.get("fidelity") for s in shots)
    assert all(s.get("camera") for s in shots)
    assert shots[0]["template_id"] == "gadget_demo"
