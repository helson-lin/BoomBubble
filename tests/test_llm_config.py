import os

from boombuble.config import Settings, get_settings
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
