import json

from boombuble import provider_config
from boombuble.config import Settings, get_settings
from boombuble.llm.base import ChatMessage
from boombuble.llm.factory import get_llm_client


def test_default_llm_provider_is_volcengine(monkeypatch):
    # Clear env that might override defaults in CI/dev
    for key in (
        "LLM_PROVIDER",
        "LLM_BASE_URL",
        "LLM_API_KEY",
        "LLM_MODEL",
        "VOLC_LLM_API_KEY",
        "VOLC_LLM_BASE_URL",
        "VOLC_LLM_MODEL",
    ):
        monkeypatch.delenv(key, raising=False)

    get_settings.cache_clear()
    get_llm_client.cache_clear()
    s = Settings(_env_file=None)
    assert s.llm_provider == "volcengine"
    assert "volces.com" in s.llm_base_url or "ark" in s.llm_base_url


def test_volc_keys_override_generic(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "volcengine")
    monkeypatch.setenv("LLM_API_KEY", "generic-key")
    monkeypatch.setenv("LLM_MODEL", "generic-model")
    monkeypatch.setenv("VOLC_LLM_API_KEY", "volc-key")
    monkeypatch.setenv("VOLC_LLM_MODEL", "ep-test-001")
    monkeypatch.setenv("VOLC_LLM_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3")

    s = Settings(_env_file=None)
    assert s.llm_api_key == "volc-key"
    assert s.llm_model == "ep-test-001"


def test_deepseek_channel_defaults_and_key(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "deepseek")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "deepseek-key")
    monkeypatch.delenv("DEEPSEEK_LLM_API_KEY", raising=False)
    monkeypatch.delenv("DEEPSEEK_LLM_BASE_URL", raising=False)
    monkeypatch.delenv("DEEPSEEK_LLM_MODEL", raising=False)

    s = Settings(_env_file=None)
    assert s.llm_provider == "deepseek"
    assert s.resolved_llm() == (
        "https://api.deepseek.com",
        "deepseek-key",
        "deepseek-chat",
    )


def test_channel_specific_resolution_does_not_mix_tts_credentials(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "tencent")
    monkeypatch.setenv("TENCENT_LLM_API_KEY", "hunyuan-key")
    monkeypatch.setenv("TENCENT_SECRET_ID", "tts-id")
    monkeypatch.setenv("TENCENT_SECRET_KEY", "tts-secret")

    s = Settings(_env_file=None)
    assert s.resolved_llm() == (
        "https://api.hunyuan.cloud.tencent.com/v1",
        "hunyuan-key",
        "hunyuan-vision",
    )
    assert s.tencent_secret_id == "tts-id"
    assert s.tencent_secret_key == "tts-secret"


def test_newapi_custom_endpoint_and_client(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "newapi")
    monkeypatch.setenv("NEWAPI_BASE_URL", "http://newapi.local/v1/")
    monkeypatch.setenv("NEWAPI_API_KEY", "gateway-key")
    monkeypatch.setenv("NEWAPI_MODEL", "qwen-vl-max")

    get_settings.cache_clear()
    get_llm_client.cache_clear()
    s = Settings(_env_file=None)
    assert s.resolved_llm() == (
        "http://newapi.local/v1",
        "gateway-key",
        "qwen-vl-max",
    )
    client = get_llm_client()
    assert client.provider == "newapi"
    assert client.base_url == "http://newapi.local/v1"
    get_llm_client.cache_clear()


def test_apimart_shared_endpoint_and_llm_client(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "apimart")
    monkeypatch.setenv("APIMART_API_KEY", "apimart-key")
    monkeypatch.setenv("APIMART_BASE_URL", "https://api.apimart.ai/v1/")
    monkeypatch.setenv("APIMART_LLM_MODEL", "gpt-5")

    get_settings.cache_clear()
    get_llm_client.cache_clear()
    settings = Settings(_env_file=None)
    assert settings.resolved_llm() == (
        "https://api.apimart.ai/v1",
        "apimart-key",
        "gpt-5",
    )
    client = get_llm_client()
    assert client.provider == "apimart"
    assert client.base_url == "https://api.apimart.ai/v1"
    get_llm_client.cache_clear()
    get_settings.cache_clear()


def test_llm_client_uses_bound_snapshot_with_rotated_key(monkeypatch):
    monkeypatch.setitem(
        provider_config._OVERRIDES,
        ("newapi", "llm"),
        {
            "config_id": "llm-row",
            "provider": "newapi",
            "capability": "llm",
            "enabled": True,
            "version": 4,
            "api_key": "rotated-key",
            "base_url": "https://gateway.example/v1",
            "default_model": "current-model",
            "config": {"pricing": {"queued-model": {"input_per_1k_tokens": 0.1}}},
            "last_test_status": "success",
        },
    )
    snapshot = json.dumps(
        {
            "name": "newapi",
            "capability": "llm",
            "model": "queued-model",
            "config_version": 4,
            "source": "database",
            "config_id": "llm-row",
            "verified_at_enqueue": True,
            "base_url": "https://gateway.example/v1",
            "config": {},
        },
        sort_keys=True,
    )
    get_llm_client.cache_clear()

    client = get_llm_client("newapi", snapshot)

    assert client.api_key == "rotated-key"
    assert client.base_url == "https://gateway.example/v1"
    assert client.model == "queued-model"
    get_llm_client.cache_clear()


def test_openai_compatible_client_keeps_multimodal_message_shape():
    from boombuble.llm.openai_compatible import OpenAICompatibleClient

    client = OpenAICompatibleClient(
        base_url="https://example.test/v1",
        api_key="key",
        model="vision-model",
        provider="tencent",
    )
    message = ChatMessage(
        role="user",
        content=[
            {"type": "text", "text": "描述这张图"},
            {"type": "image_url", "image_url": {"url": "https://example.test/a.png"}},
        ],
    )
    assert message.content[1]["type"] == "image_url"
    assert client.provider == "tencent"


def test_apimart_completion_envelope_is_unwrapped():
    from boombuble.llm.openai_compatible import _normalize_completion_payload

    completion = {
        "choices": [
            {"message": {"role": "assistant", "content": "连接成功"}}
        ],
        "model": "gpt-5",
    }
    assert _normalize_completion_payload(
        {"code": 200, "data": completion}, ""
    ) == completion
