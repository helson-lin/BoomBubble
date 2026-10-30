"""Shared test fixtures.

The model catalog only advertises providers that carry working credentials
(`provider_available`), so tests that name a concrete provider/model pair would
otherwise pass or fail depending on whatever happens to sit in the developer's
environment or `.env`. CI has no credentials at all, which is the honest
baseline — these fixtures make that dependency explicit instead of ambient.
"""

from __future__ import annotations

from typing import Any

import pytest

from boombuble import provider_config


def _override(provider: str, capability: str, model: str) -> dict[str, Any]:
    return {
        "provider": provider,
        "capability": capability,
        "api_key": "test-key",
        "default_model": model,
        "enabled": True,
        "is_default": False,
        "last_test_status": "success",
    }


@pytest.fixture
def configured_providers(monkeypatch: pytest.MonkeyPatch):
    """Advertise the provider/model pairs the catalog-dependent tests name.

    Credentials are placeholders: nothing here reaches a provider, it only
    makes the catalog list these pairs as available.
    """

    rows = {
        ("volcengine", "image"): "doubao-seedream-5-0-lite-260128",
        ("volcengine", "video"): "doubao-seedance-2-0-mini-260615",
        ("tencent", "image"): "hy-image-lite",
        ("minimax", "llm"): "MiniMax-M2.1",
    }
    for (provider, capability), model in rows.items():
        monkeypatch.setitem(
            provider_config._OVERRIDES,
            (provider, capability),
            _override(provider, capability, model),
        )
    return rows
