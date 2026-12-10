from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"


def _read(name: str) -> str:
    return (DOCS / name).read_text(encoding="utf-8")


def test_agent_runtime_is_the_declared_living_architecture():
    runtime = _read("agent-runtime.md")

    assert "当前架构唯一事实来源" in runtime
    assert "CanvasGraph" in runtime
    assert "兼容镜像" in runtime
    assert "存在 normalized head 后" in runtime
    assert "固定 Pipeline" in runtime
    assert "不会注册成当前 ReAct 工具" in runtime


def test_tool_inventory_matches_durable_canvas_execution_and_storage():
    inventory = _read("agent-tools.md")

    assert "POST /canvas-tasks" in inventory
    assert "CanvasTaskService.enqueue_explicit" in inventory
    assert "immutable `CanvasGraph` revision" in inventory
    assert "FFmpeg 混流成片（待接）" not in inventory
    assert "画布持久化于 `job.meta.free_graph`" not in inventory

    assert "多个独立 text 节点" in inventory
    assert "`duration_sec=15`" in inventory


def test_product_video_design_cannot_be_mistaken_for_registered_tools():
    design = _read("product-video-agent-design.md")

    assert "专业能力蓝图，不是当前工具清单" in design
    assert "未注册前不得" in design
    assert "当前 ReAct 已注册；以 `agent-tools.md` 为准" in design


def test_runtime_documents_require_editable_script_breakdown_cards():
    runtime = _read("agent-runtime.md")

    assert "多个独立 text 画布节点" in runtime
    assert "角色/道具/场景不得合并" in runtime
    assert "`duration_sec=15`" in runtime


def test_historical_todos_link_to_current_corrections():
    for name in ("agent-p0-p1-todo.md", "agent-p2-todo.md"):
        content = _read(name)
        assert "历史阶段记录" in content
        assert "agent-review-todo-2026-08-12.md" in content
        assert "agent-runtime.md" in content


def test_current_review_records_commit_commands_and_ci_boundary():
    review = _read("agent-review-todo-2026-08-12.md")

    assert "验证 commit：`1799cdc`" in review
    assert "APP_ENV=test .venv/bin/pytest -q" in review
    assert "npm test -- --run" in review
    assert "npm run build" in review
    assert "npm run lint" in review
    assert "不替代后续 CI 发布门禁" in review
