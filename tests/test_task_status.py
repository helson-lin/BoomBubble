import re
from pathlib import Path

from boombuble.schemas.enums import TaskStatus

ROOT = Path(__file__).resolve().parents[1]


def test_task_status_is_the_canonical_runtime_vocabulary():
    assert [status.value for status in TaskStatus] == [
        "pending",
        "running",
        "success",
        "failed",
        "skipped",
        "cancelled",
        "cached",
    ]


def test_idle_and_queued_are_not_persisted_task_statuses():
    values = {status.value for status in TaskStatus}
    assert "idle" not in values
    assert "queued" not in values


def test_dashboard_run_status_matches_backend_and_only_normalizes_legacy_queued():
    source = (ROOT / "apps/dashboard/src/lib/runStatus.ts").read_text(
        encoding="utf-8"
    )
    for value in (status.value for status in TaskStatus):
        assert f'"{value}"' in source
    assert 'if (status === "queued") return "pending"' in source
    assert source.count('"queued"') == 1


def test_dashboard_queue_code_does_not_create_queued_statuses():
    for relative in ("apps/dashboard/src/lib/canvasP0.ts", "apps/dashboard/src/App.tsx"):
        source = (ROOT / relative).read_text(encoding="utf-8")
        assert not re.search(r"status\s*:\s*['\"]queued['\"]", source)
        assert not re.search(r"setStatus\(['\"]queued['\"]\)", source)


def test_canvas_request_builder_forwards_text_and_tts_inputs():
    source = (ROOT / "apps/dashboard/src/lib/canvasExecution.ts").read_text(
        encoding="utf-8"
    )
    assert 'node.kind === "text" || node.kind === "subtitle"' in source
    assert "? textContent" in source
    assert 'node.kind === "tts"\n        ? node.provider' in source
    assert "PROCESSING_KINDS.has(node.kind)" in source
    assert '? node.provider || "local"' in source
    assert 'voice: node.kind === "tts" ? node.voice : undefined' in source


def test_legacy_canvas_has_no_text_or_tts_manual_run_rejection():
    source = (
        ROOT / "apps/dashboard/src/components/canvas/FreeCanvas.tsx"
    ).read_text(encoding="utf-8")
    for rejected_copy in (
        "文本节点暂不支持独立运行",
        "TTS 节点暂不支持独立运行",
        "暂不支持运行文本节点",
        "暂不支持运行 TTS 节点",
    ):
        assert rejected_copy not in source
