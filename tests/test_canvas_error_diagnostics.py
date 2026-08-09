import pytest

from boombuble.orchestrator.error_diagnostics import classify_canvas_error


@pytest.mark.parametrize(
    ("message", "code", "category", "retryable", "auto_retry"),
    [
        ("HTTP 400 invalid parameter", "invalid_request", "parameter", False, False),
        (
            "HTTP 401 invalid api key=sk-super-secret",
            "provider_auth_failed",
            "authentication",
            False,
            False,
        ),
        ("402 insufficient balance", "provider_quota_exhausted", "quota", False, False),
        ("429 too many requests", "rate_limited", "rate_limit", True, True),
        ("RunningHub API error 421: TASK_QUEUE_MAXED", "rate_limited", "rate_limit", True, True),
        (
            "RunningHub API error 416: TASK_CREATE_FAILED_BY_NOT_ENOUGH_WALLET",
            "provider_quota_exhausted",
            "quota",
            False,
            False,
        ),
        (
            "RunningHub API error 380: WORKFLOW_NOT_EXISTS",
            "invalid_request",
            "parameter",
            False,
            False,
        ),
        (
            "RunningHub API error 433: VALIDATE_PROMPT_FAILED",
            "invalid_request",
            "parameter",
            False,
            False,
        ),
        ("request timed out", "provider_timeout", "timeout", True, False),
        ("503 provider unavailable", "provider_unavailable", "provider", True, False),
        ("worker_lost", "worker_lost", "worker", True, False),
    ],
)
def test_canvas_failure_taxonomy(message, code, category, retryable, auto_retry):
    result = classify_canvas_error(message)
    assert result["error_code"] == code
    assert result["error_category"] == category
    assert result["retryable"] is retryable
    assert result["auto_retry"] is auto_retry


def test_diagnostics_extract_request_id_and_redact_credentials():
    result = classify_canvas_error(
        'HTTP 401 Authorization: Bearer token-secret request_id=req-12345 SecretKey="value"'
    )
    assert result["provider_request_id"] == "req-12345"
    assert "token-secret" not in result["technical_message"]
    assert 'SecretKey="value"' not in result["technical_message"]


def test_timeout_extracts_provider_task_id_for_idempotent_query():
    result = classify_canvas_error("MiniMax video task timeout: task-abc-123")
    assert result["error_code"] == "provider_timeout"
    assert result["provider_task_id"] == "task-abc-123"


def test_video_constraint_keeps_actionable_model_detail():
    result = classify_canvas_error(
        "video_model_constraint: MiniMax Hailuo 2.3 Fast 参数不符合模型要求：1080P 仅支持 6s"
    )

    assert result["error_code"] == "video_parameter_unsupported"
    assert result["retryable"] is False
    assert result["user_message"] == ("MiniMax Hailuo 2.3 Fast 参数不符合模型要求：1080P 仅支持 6s")
