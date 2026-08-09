from boombuble.orchestrator.node_execution import NodeExecutionRequest
from boombuble.orchestrator.run_snapshot import build_run_snapshot


def test_snapshot_is_secret_free_and_order_stable(monkeypatch):
    monkeypatch.setattr(
        "boombuble.orchestrator.run_snapshot.provider_runtime_snapshot",
        lambda: {"image": {"provider": "volcengine", "model": "seedream", "config_version": 7}},
    )
    monkeypatch.setattr(
        "boombuble.orchestrator.run_snapshot.get_provider_override",
        lambda *_args: {"version": 7},
    )
    monkeypatch.setattr(
        "boombuble.orchestrator.run_snapshot.effective_config",
        lambda *_args: {
            "default_model": "seedream",
            "base_url": "https://ark.example/v3",
            "api_key": "sk-never-store-this",
            "config": {"region": "cn"},
        },
    )
    first = build_run_snapshot(
        NodeExecutionRequest(
            job_id="job",
            node_id="node",
            kind="gen_image",
            model="seedream",
            provider="volcengine",
            parent_uris=["b", "a", "a"],
            parent_artifact_ids=["z", "a"],
            reference_uris=["ref-2", "ref-1"],
        )
    )
    second = build_run_snapshot(
        NodeExecutionRequest(
            job_id="job",
            node_id="node",
            kind="gen_image",
            model="seedream",
            provider="volcengine",
            parent_uris=["a", "b"],
            parent_artifact_ids=["a", "z"],
            reference_uris=["ref-1", "ref-2"],
        )
    )
    assert first["input_fingerprint"] == second["input_fingerprint"]
    assert first["provider"]["config_version"] == 7
    assert "api_key" not in first["provider"]
    assert "sk-never-store-this" not in str(first)


def test_snapshot_changes_when_execution_affecting_input_changes(monkeypatch):
    monkeypatch.setattr(
        "boombuble.orchestrator.run_snapshot.provider_runtime_snapshot",
        lambda: {"llm": {"provider": "newapi", "model": "gpt", "config_version": 1}},
    )
    monkeypatch.setattr("boombuble.orchestrator.run_snapshot.get_provider_override", lambda *_: None)
    monkeypatch.setattr("boombuble.orchestrator.run_snapshot.effective_config", lambda *_: {})
    base = NodeExecutionRequest(job_id="job", node_id="node", kind="text", content="one")
    changed = base.model_copy(update={"content": "two"})
    assert build_run_snapshot(base)["input_fingerprint"] != build_run_snapshot(changed)["input_fingerprint"]


def test_processing_snapshot_uses_runninghub_capability(monkeypatch):
    monkeypatch.setattr(
        "boombuble.orchestrator.run_snapshot.provider_runtime_snapshot",
        lambda: {
            "processing": {
                "provider": "runninghub",
                "model": "workflow",
                "config_version": 3,
            }
        },
    )
    monkeypatch.setattr(
        "boombuble.orchestrator.run_snapshot.get_provider_override",
        lambda *_: {"version": 3},
    )
    monkeypatch.setattr(
        "boombuble.orchestrator.run_snapshot.effective_config",
        lambda *_: {
            "default_model": "workflow",
            "base_url": "https://www.runninghub.cn",
            "config": {
                "workflows": {
                    "upscale": {"endpoint": "/run/workflow/2004148282525949953"}
                }
            },
        },
    )

    snapshot = build_run_snapshot(
        NodeExecutionRequest(job_id="job", node_id="upscale", kind="upscale")
    )

    assert snapshot["provider"]["name"] == "runninghub"
    assert snapshot["provider"]["capability"] == "processing"
    assert snapshot["provider"]["config_version"] == 3
