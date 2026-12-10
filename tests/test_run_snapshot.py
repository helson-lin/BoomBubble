from boombuble.orchestrator.node_execution import NodeExecutionRequest
from boombuble.orchestrator.run_snapshot import (
    build_provider_execution_snapshot,
    build_run_snapshot,
)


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
    monkeypatch.setattr(
        "boombuble.orchestrator.run_snapshot.get_provider_override", lambda *_: None
    )
    monkeypatch.setattr("boombuble.orchestrator.run_snapshot.effective_config", lambda *_: {})
    base = NodeExecutionRequest(job_id="job", node_id="node", kind="text", content="one")
    changed = base.model_copy(update={"content": "two"})
    assert (
        build_run_snapshot(base)["input_fingerprint"]
        != build_run_snapshot(changed)["input_fingerprint"]
    )


def test_text_snapshot_is_explicitly_local_and_provider_free():
    snapshot = build_run_snapshot(
        NodeExecutionRequest(
            job_id="job",
            node_id="text",
            kind="text",
            content="deterministic body",
            provider="deepseek",
            model="must-not-survive",
        )
    )

    assert snapshot["provider"] == {
        "name": "local",
        "capability": "local",
        "model": None,
        "adapter": None,
        "config_version": 0,
        "source": "local",
        "config_id": None,
        "verified_at_enqueue": True,
        "base_url": None,
        "config": {},
        "adapter_config": {},
    }
    assert snapshot["request"]["provider"] == "local"
    assert "model" not in snapshot["request"]


def test_llm_provider_snapshot_preserves_public_numeric_token_rates(monkeypatch):
    monkeypatch.setattr(
        "boombuble.orchestrator.run_snapshot.provider_runtime_snapshot",
        lambda: {"llm": {"provider": "newapi", "model": "queued-model"}},
    )
    monkeypatch.setattr(
        "boombuble.orchestrator.run_snapshot.get_provider_override",
        lambda *_args: {"version": 2, "config_id": "provider-row"},
    )
    monkeypatch.setattr(
        "boombuble.orchestrator.run_snapshot.effective_config",
        lambda *_args: {
            "default_model": "queued-model",
            "base_url": "https://gateway.example/v1",
            "api_key": "must-not-persist",
            "config": {
                "pricing": {
                    "queued-model": {
                        "input_per_1k_tokens": 0.001,
                        "output_per_1k_tokens": 0.002,
                    }
                }
            },
        },
    )

    snapshot = build_provider_execution_snapshot("newapi", "llm", "queued-model")

    assert snapshot["config"]["pricing"]["queued-model"] == {
        "input_per_1k_tokens": 0.001,
        "output_per_1k_tokens": 0.002,
    }
    assert "must-not-persist" not in str(snapshot)


def test_force_is_a_dispatch_choice_not_a_cache_identity():
    request = NodeExecutionRequest(
        job_id="job",
        node_id="timeline",
        kind="timeline",
        content="same inputs",
    )

    regular = build_run_snapshot(request, force=False)
    forced = build_run_snapshot(request, force=True)

    assert regular["force"] is False
    assert forced["force"] is True
    assert regular["input_fingerprint"] == forced["input_fingerprint"]


def test_signed_input_media_references_have_stable_safe_identity():
    first = NodeExecutionRequest(
        job_id="job",
        node_id="timeline",
        kind="timeline",
        input_media=[
            {
                "uri": "https://cdn.example/frame.png?X-Amz-Signature=one&quality=90",
                "node_id": "image",
            }
        ],
    )
    second = first.model_copy(
        update={
            "input_media": [
                {
                    "uri": "https://cdn.example/frame.png?quality=90&X-Amz-Signature=two",
                    "node_id": "image",
                }
            ]
        }
    )

    first_snapshot = build_run_snapshot(first)
    second_snapshot = build_run_snapshot(second)

    assert first_snapshot["input_fingerprint"] == second_snapshot["input_fingerprint"]
    assert first_snapshot["request"]["input_media"][0]["uri"] == (
        "https://cdn.example/frame.png?quality=90"
    )
    assert first_snapshot["upstream"]["media"] == first_snapshot["request"]["input_media"]


def test_token_bearing_urls_are_redacted_without_cross_asset_cache_collision():
    first = NodeExecutionRequest(
        job_id="job",
        node_id="timeline",
        kind="timeline",
        input_media=[{"uri": "https://cdn.example/object?token=asset-A"}],
    )
    second = first.model_copy(
        update={
            "input_media": [
                {"uri": "https://cdn.example/object?token=asset-B"},
            ]
        }
    )

    first_snapshot = build_run_snapshot(first)
    second_snapshot = build_run_snapshot(second)

    assert first_snapshot["input_fingerprint"] != second_snapshot["input_fingerprint"]
    assert first_snapshot["request"]["input_media"][0]["uri"] == ("https://cdn.example/object")
    assert "asset-A" not in str(first_snapshot)
    assert "asset-B" not in str(second_snapshot)


def test_tencent_snapshot_pins_the_execution_adapter(monkeypatch):
    monkeypatch.setattr(
        "boombuble.orchestrator.run_snapshot.provider_runtime_snapshot",
        lambda: {"image": {"provider": "tencent", "model": "hy-image-v3.0"}},
    )
    monkeypatch.setattr(
        "boombuble.orchestrator.run_snapshot.get_provider_override",
        lambda *_args: {"version": 4, "config_id": "provider-row"},
    )
    monkeypatch.setattr(
        "boombuble.orchestrator.run_snapshot.effective_config",
        lambda *_args: {
            "default_model": "hy-image-v3.0",
            "base_url": "https://hunyuan.tencentcloudapi.com",
            "secret_id": "never-store",
            "secret_key": "never-store",
            "config": {"region": "ap-guangzhou"},
        },
    )

    snapshot = build_run_snapshot(
        NodeExecutionRequest(
            job_id="job",
            node_id="image",
            kind="gen_image",
            provider="tencent",
            model="hy-image-v3.0",
        )
    )

    assert snapshot["provider"]["adapter"] == "tencent_aiart"
    assert snapshot["provider"]["base_url"] == "https://aiart.tencentcloudapi.com"
    assert snapshot["provider"]["config_id"] == "provider-row"
    assert snapshot["provider"]["adapter_config"] == {
        "api_version": "2022-12-29",
        "base_url": "https://aiart.tencentcloudapi.com",
        "region": "ap-guangzhou",
    }
    assert "never-store" not in str(snapshot)


def test_snapshot_resolves_media_defaults_into_the_request(monkeypatch):
    settings = type(
        "Settings",
        (),
        {
            "volc_image_size": "1111x2222",
            "volc_video_ratio": "4:3",
            "volc_video_duration_sec": 9,
            "volc_video_resolution": "480p",
        },
    )()
    monkeypatch.setattr("boombuble.orchestrator.run_snapshot.get_settings", lambda: settings)
    monkeypatch.setattr(
        "boombuble.orchestrator.run_snapshot.provider_runtime_snapshot",
        lambda: {
            "image": {"provider": "volcengine", "model": "custom-image"},
            "video": {"provider": "volcengine", "model": "custom-video"},
        },
    )
    monkeypatch.setattr(
        "boombuble.orchestrator.run_snapshot.get_provider_override", lambda *_args: None
    )
    monkeypatch.setattr(
        "boombuble.orchestrator.run_snapshot.effective_config",
        lambda _provider, capability: {
            "default_model": f"custom-{capability}",
            "base_url": "https://provider.example/v1",
            "config": {},
        },
    )

    image = build_run_snapshot(
        NodeExecutionRequest(job_id="job", node_id="image", kind="gen_image")
    )
    video = build_run_snapshot(
        NodeExecutionRequest(job_id="job", node_id="video", kind="gen_video")
    )

    assert image["request"]["image_size"] == "1111x2222"
    assert image["request"]["provider"] == "volcengine"
    assert image["request"]["model"] == "custom-image"
    assert video["request"]["aspect_ratio"] == "4:3"
    assert video["request"]["duration_sec"] == 9
    assert video["request"]["video_resolution"] == "480p"


def test_tencent_aiart_snapshot_pins_custom_gateway_and_version(monkeypatch):
    monkeypatch.setattr(
        "boombuble.orchestrator.run_snapshot.provider_runtime_snapshot",
        lambda: {"image": {"provider": "tencent", "model": "hy-image-v3.0"}},
    )
    monkeypatch.setattr(
        "boombuble.orchestrator.run_snapshot.get_provider_override",
        lambda *_args: {
            "version": 3,
            "config_id": "tencent-row",
            "secret_id": "secret-id",
            "secret_key": "secret-key",
            "base_url": "https://aiart-gateway.example/v2",
        },
    )
    monkeypatch.setattr(
        "boombuble.orchestrator.run_snapshot.effective_config",
        lambda *_args: {
            "default_model": "hy-image-v3.0",
            "base_url": "https://aiart-gateway.example/v2",
            "secret_id": "secret-id",
            "secret_key": "secret-key",
            "config": {
                "region": "ap-shanghai",
                "aiart_version": "2099-01-01",
            },
        },
    )

    snapshot = build_run_snapshot(
        NodeExecutionRequest(
            job_id="job",
            node_id="image",
            kind="gen_image",
            provider="tencent",
            model="hy-image-v3.0",
        )
    )

    assert snapshot["provider"]["adapter"] == "tencent_aiart"
    assert snapshot["provider"]["adapter_config"] == {
        "api_version": "2099-01-01",
        "base_url": "https://aiart-gateway.example/v2",
        "region": "ap-shanghai",
    }


def test_explicit_nondefault_provider_does_not_inherit_default_provider_model(
    monkeypatch,
):
    monkeypatch.setattr(
        "boombuble.orchestrator.run_snapshot.provider_runtime_snapshot",
        lambda: {
            "image": {
                "provider": "volcengine",
                "model": "seedream-default",
                "config_version": 17,
            }
        },
    )
    monkeypatch.setattr(
        "boombuble.orchestrator.run_snapshot.get_provider_override",
        lambda provider, _capability: {"version": 4} if provider == "tencent" else None,
    )
    monkeypatch.setattr(
        "boombuble.orchestrator.run_snapshot.effective_config",
        lambda provider, _capability: (
            {
                "default_model": "hy-image-v3.0",
                "base_url": "https://hunyuan.tencentcloudapi.com",
                "secret_id": "secret-id",
                "secret_key": "secret-key",
                "config": {},
            }
            if provider == "tencent"
            else {}
        ),
    )

    snapshot = build_run_snapshot(
        NodeExecutionRequest(
            job_id="job",
            node_id="image",
            kind="gen_image",
            provider="tencent",
        )
    )

    assert snapshot["provider"]["name"] == "tencent"
    assert snapshot["provider"]["model"] == "hy-image-v3.0"
    assert snapshot["provider"]["config_version"] == 4
    assert snapshot["provider"]["adapter"] == "tencent_aiart"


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
            "config": {"workflows": {"upscale": {"endpoint": "/run/workflow/2004148282525949953"}}},
        },
    )

    snapshot = build_run_snapshot(
        NodeExecutionRequest(job_id="job", node_id="upscale", kind="upscale")
    )

    assert snapshot["provider"]["name"] == "runninghub"
    assert snapshot["provider"]["capability"] == "processing"
    assert snapshot["provider"]["config_version"] == 3
