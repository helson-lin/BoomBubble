import pytest
from pydantic import ValidationError

from boombuble.schemas.api import AgentMessageRequest
from boombuble.schemas.product import ProductBrief
from boombuble.schemas.script import ScriptPackage, ScriptSegment
from boombuble.schemas.storyboard import StoryboardShot, StoryboardTimeline


def test_product_brief_roundtrip():
    brief = ProductBrief(
        product_id="sku_001",
        product_name="SonicBrush Pro",
        price=199,
        selling_points=["声波清洁", "90天续航"],
        pain_points=["刷不干净"],
        assets={
            "images": ["file:///tmp/p1.jpg", "file:///tmp/p2.jpg", "file:///tmp/p3.jpg"],
            "files": [
                {
                    "uri": "file:///tmp/brief.md",
                    "name": "brief.md",
                    "mime_type": "text/markdown",
                }
            ],
        },
    )
    data = brief.model_dump(mode="json")
    restored = ProductBrief.model_validate(data)
    assert restored.product_name == "SonicBrush Pro"
    assert len(restored.assets.images) == 3
    assert restored.assets.files[0].name == "brief.md"


def test_script_package_structure():
    pkg = ScriptPackage(
        job_id="job_1",
        hooks=["还在用刷不干净的牙刷吗？"],
        main_script=[
            ScriptSegment(start=0.0, end=2.8, text="还在用刷不干净的牙刷吗？"),
            ScriptSegment(start=2.8, end=7.5, text="这支声波电动牙刷，高频震动。"),
        ],
        cta="点下方链接",
        cover_titles=["学生党电动牙刷别瞎买"],
    )
    assert pkg.main_script[0].text.startswith("还在用")


def test_storyboard_timeline():
    tl = StoryboardTimeline(
        job_id="job_1",
        shots=[
            StoryboardShot(
                shot_id="s1",
                start=0.0,
                end=2.8,
                visual_type="product_closeup",
                asset_ref="p1.jpg",
                subtitle="钩子",
                motion="slow_zoom_in",
            )
        ],
    )
    assert tl.shots[0].shot_id == "s1"


def test_agent_message_request_preserves_explicit_execution_and_approval():
    request = AgentMessageRequest.model_validate(
        {
            "message": "批准执行",
            "execution_mode": "execute",
            "approval": {
                "approval_id": "approval_123",
                "decision": "approve",
            },
            "client_request_id": "request-123",
        }
    )

    assert request.execution_mode == "execute"
    assert request.approval is not None
    assert request.approval.approval_id == "approval_123"
    assert request.approval.decision == "approve"
    assert AgentMessageRequest(message="legacy").execution_mode == "analyze"

    with pytest.raises(ValidationError):
        AgentMessageRequest(message="bad", execution_mode="mutate")
