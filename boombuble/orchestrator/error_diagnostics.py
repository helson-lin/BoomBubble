"""Safe, actionable failure diagnostics for durable canvas execution."""

from __future__ import annotations

import re
from typing import Any

from boombuble.orchestrator.canvas_runtime import sanitize_run_message

_REQUEST_ID = re.compile(
    r"(?i)(?:request[_ -]?id|req[_ -]?id|x-request-id)\s*[:=]\s*[\"']?([A-Za-z0-9._:-]{4,128})"
)
_PROVIDER_TASK_ID = re.compile(
    r"(?i)(?:video\s+)?task(?:[_ -]?id|\s+timeout)?\s*[:=]\s*[\"']?([A-Za-z0-9._:-]{4,128})"
)


def _contains(message: str, *needles: str) -> bool:
    lowered = message.lower()
    return any(needle in lowered for needle in needles)


def classify_canvas_error(error: BaseException | str) -> dict[str, Any]:
    """Convert provider/runtime failures to a secret-free stable contract.

    Automatic replay is deliberately limited to rate-limit responses: those
    responses explicitly state the request was not accepted. Timeouts and 5xx
    failures remain manually retryable because a provider may already be
    processing the original request.
    """

    safe = sanitize_run_message(str(error)) or "unknown canvas execution error"
    request_match = _REQUEST_ID.search(safe)
    request_id = request_match.group(1) if request_match else None
    task_match = _PROVIDER_TASK_ID.search(safe)
    provider_task_id = task_match.group(1) if task_match else None
    diagnostic: dict[str, Any] = {
        "error_code": "internal_error",
        "error_category": "internal",
        "retryable": True,
        "auto_retry": False,
        "user_message": "运行失败，请稍后重试；如持续出现，请联系管理员。",
        "provider_request_id": request_id,
        "provider_task_id": provider_task_id,
        "technical_message": safe,
    }
    if _contains(safe, "video_model_constraint"):
        detail = safe.split("video_model_constraint:", 1)[-1].strip()
        diagnostic.update(
            error_code="video_parameter_unsupported",
            error_category="parameter",
            retryable=False,
            user_message=detail or "视频参数不符合当前模型支持范围。",
        )
    elif _contains(
        safe,
        "429",
        "rate limit",
        "too many requests",
        "限流",
        "api error 421",
        "task_queue_maxed",
        "task_instance_maxed",
    ):
        diagnostic.update(
            error_code="rate_limited",
            error_category="rate_limit",
            retryable=True,
            auto_retry=True,
            user_message="渠道请求过于频繁，平台将自动退避重试。",
        )
    elif _contains(safe, "401", "403", "unauthorized", "forbidden", "invalid api key", "signature"):
        diagnostic.update(
            error_code="provider_auth_failed",
            error_category="authentication",
            retryable=False,
            user_message="模型渠道鉴权失败，请联系管理员检查渠道凭据。",
        )
    elif _contains(
        safe,
        "402",
        "quota",
        "insufficient balance",
        "insufficient credit",
        "余额不足",
        "额度不足",
        "api error 416",
        "not_enough_wallet",
    ):
        diagnostic.update(
            error_code="provider_quota_exhausted",
            error_category="quota",
            retryable=False,
            user_message="模型渠道额度不足，请联系管理员充值或切换渠道。",
        )
    elif _contains(
        safe,
        "400",
        "validation",
        "invalid parameter",
        "bad request",
        "参数错误",
        "api error 380",
        "workflow_not_exists",
        "api error 433",
        "validate_prompt_failed",
        "node info error",
    ):
        diagnostic.update(
            error_code="invalid_request",
            error_category="parameter",
            retryable=False,
            user_message="节点参数不符合模型要求，请修改配置后重新运行。",
        )
    elif _contains(safe, "timeout", "timed out", "504", "超时"):
        diagnostic.update(
            error_code="provider_timeout",
            error_category="timeout",
            retryable=True,
            auto_retry=False,
            user_message="渠道响应超时，结果状态可能不确定；请确认渠道任务后再重试。",
        )
    elif _contains(safe, "500", "502", "503", "unavailable", "connection refused", "dns"):
        diagnostic.update(
            error_code="provider_unavailable",
            error_category="provider",
            retryable=True,
            auto_retry=False,
            user_message="模型渠道暂时不可用，请稍后重试或切换渠道。",
        )
    elif _contains(safe, "worker_lost", "worker lease expired"):
        diagnostic.update(
            error_code="worker_lost",
            error_category="worker",
            retryable=True,
            auto_retry=False,
            user_message="执行进程失联，平台已停止等待该次结果，可安全重试。",
        )
    return diagnostic
