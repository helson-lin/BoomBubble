from fastapi.routing import APIRoute

from boombuble.api.main import app
from boombuble.api.openapi import undocumented_operations


def test_every_public_api_has_openapi_metadata():
    assert undocumented_operations(app) == []

    routes = [route for route in app.routes if isinstance(route, APIRoute)]
    assert routes
    assert all(route.operation_id for route in routes)
    assert all(route.summary for route in routes)
    assert all(route.description for route in routes)
    operation_ids = [str(route.operation_id) for route in routes]
    assert len(operation_ids) == len(set(operation_ids))


def test_openapi_schema_exposes_all_documentation_surfaces():
    schema = app.openapi()

    assert schema["info"]["title"] == "BoomBubble API"
    assert schema["info"]["version"]
    assert {item["name"] for item in schema["tags"]} == {
        "video-jobs",
        "catalog",
        "uploads",
        "media",
        "skills",
        "system",
        "auth",
        "admin",
    }
    assert "/api/v1/video-jobs/{job_id}/agent-stream" in schema["paths"]
    assert "/api/v1/video-jobs/{job_id}/agent-messages" not in schema["paths"]
    assert "/api/v1/video-jobs/{job_id}/agent-sessions" in schema["paths"]
    assert "/api/v1/video-jobs/{job_id}/agent-sessions/{session_id}" in schema["paths"]
    binding_path = "/api/v1/video-jobs/{job_id}/agent-sessions/{session_id}/skill"
    assert binding_path in schema["paths"]
    assert schema["paths"][binding_path]["put"]["operationId"] == "bindAgentSessionSkill"
    assert (
        schema["paths"][binding_path]["delete"]["operationId"]
        == "unbindAgentSessionSkill"
    )
    assert "/api/v1/skills" in schema["paths"]
    assert "/api/v1/skills/{skill_id}/publish" in schema["paths"]
    assert "/api/v1/skills/{skill_id}/validate" in schema["paths"]
    assert (
        schema["paths"]["/api/v1/skills"]["post"]["operationId"]
        == "createCreativeSkill"
    )
    assert (
        schema["paths"]["/api/v1/skills/{skill_id}/publish"]["post"][
            "operationId"
        ]
        == "publishCreativeSkill"
    )
    assert not any(
        marker in path
        for path in schema["paths"]
        for marker in ("marketplace", "install", "rating")
    )
    stream = schema["paths"]["/api/v1/video-jobs/{job_id}/agent-stream"]["post"]
    assert stream["operationId"] == "streamAgentMessage"
    assert "text/event-stream" in stream["responses"]["200"]["content"]


def test_docs_routes_are_enabled():
    route_paths = {getattr(route, "path", "") for route in app.routes}
    assert "/docs" in route_paths
    assert "/redoc" in route_paths
    assert "/openapi.json" in route_paths
