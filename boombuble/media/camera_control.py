"""Camera composition controls shared by image and video generation."""

from __future__ import annotations

from typing import Any


def normalize_camera_control(value: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    try:
        horizontal = max(-180.0, min(180.0, float(value.get("horizontal_angle", 0))))
        vertical = max(-60.0, min(60.0, float(value.get("vertical_angle", 0))))
        distance = max(0.1, min(1.0, float(value.get("distance", 0.6))))
    except (TypeError, ValueError):
        return None
    preset = str(value.get("preset") or "").strip() or None
    return {
        "horizontal_angle": round(horizontal, 2),
        "vertical_angle": round(vertical, 2),
        "distance": round(distance, 2),
        **({"preset": preset} if preset else {}),
    }


def camera_control_from_node(value: dict[str, Any] | None) -> dict[str, Any] | None:
    """Accept both API snake_case and persisted frontend camelCase fields."""
    if not isinstance(value, dict):
        return None
    return normalize_camera_control(
        {
            "horizontal_angle": value.get(
                "horizontal_angle", value.get("horizontalAngle", 0)
            ),
            "vertical_angle": value.get(
                "vertical_angle", value.get("verticalAngle", 0)
            ),
            "distance": value.get("distance", 0.6),
            "preset": value.get("preset"),
        }
    )


def camera_control_prompt(value: dict[str, Any] | None) -> str:
    camera = normalize_camera_control(value)
    if not camera:
        return ""

    horizontal = float(camera["horizontal_angle"])
    vertical = float(camera["vertical_angle"])
    distance = float(camera["distance"])

    if abs(horizontal) < 8:
        horizontal_text = "正面视角"
    elif horizontal > 0:
        horizontal_text = "右前方三分之四视角" if horizontal < 60 else "右侧面视角"
    else:
        horizontal_text = "左前方三分之四视角" if horizontal > -60 else "左侧面视角"

    if vertical > 12:
        vertical_text = "轻微俯拍" if vertical < 30 else "明显俯拍"
    elif vertical < -12:
        vertical_text = "轻微仰拍" if vertical > -30 else "明显仰拍"
    else:
        vertical_text = "平视"

    if distance < 0.35:
        distance_text = "近距离特写"
    elif distance < 0.7:
        distance_text = "中近景"
    else:
        distance_text = "中远景或全身构图"

    return (
        f"镜头控制：{horizontal_text}，{vertical_text}，{distance_text}；"
        "保持主体身份、比例和透视关系自然。"
    )


def apply_camera_control(prompt: str, value: dict[str, Any] | None) -> str:
    camera_prompt = camera_control_prompt(value)
    text = (prompt or "").strip()
    return f"{text}\n{camera_prompt}".strip() if camera_prompt else text
