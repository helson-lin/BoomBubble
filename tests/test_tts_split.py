import json

import pytest

from boombuble import provider_config
from boombuble.tts.factory import get_tts_provider
from boombuble.tts.minimax import MiniMaxTTSProvider
from boombuble.tts.tencent import _merge_wav_bytes, _split_text


def test_split_short():
    assert _split_text("你好世界") == ["你好世界"]


def test_split_long_sentences():
    text = "第一句内容。" * 20
    parts = _split_text(text, max_chars=40)
    assert len(parts) > 1
    assert all(len(p) <= 40 for p in parts)
    assert "第一句内容" in "".join(parts)


def test_tts_factory_executes_queued_public_snapshot_with_rotated_secrets(monkeypatch):
    monkeypatch.setitem(
        provider_config._OVERRIDES,
        ("tencent", "tts"),
        {
            "provider": "tencent",
            "capability": "tts",
            "enabled": True,
            "secret_id": "rotated-id",
            "secret_key": "rotated-key",
            "default_model": "202002",
            "config": {"voice_type": 202002, "region": "current-region"},
            "last_test_status": None,
        },
    )
    get_tts_provider.cache_clear()
    snapshot = json.dumps(
        {
            "name": "tencent",
            "capability": "tts",
            "model": "101001",
            "config": {
                "voice_type": 101001,
                "region": "queued-region",
                "codec": "mp3",
                "sample_rate": 24000,
                "speed": 0,
                "volume": -2,
                "provider_project_id": 0,
            },
            "verified_at_enqueue": True,
        },
        sort_keys=True,
    )

    provider = get_tts_provider("tencent", snapshot)

    assert provider.secret_id == "rotated-id"
    assert provider.secret_key == "rotated-key"
    assert provider.voice_type == 101001
    assert provider.region == "queued-region"
    assert provider.codec == "mp3"
    assert provider.sample_rate == 24000
    assert provider.speed == 0
    assert provider.volume == -2
    assert provider.project_id == 0
    get_tts_provider.cache_clear()


def test_merge_wav_roundtrip():
    import io
    import wave

    def make_wav(nframes: int = 100) -> bytes:
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(16000)
            wf.writeframes(b"\x00\x00" * nframes)
        return buf.getvalue()

    a = make_wav(50)
    b = make_wav(70)
    merged = _merge_wav_bytes([a, b])
    with wave.open(io.BytesIO(merged), "rb") as wf:
        assert wf.getnframes() == 120


def test_tts_factory_builds_minimax_provider(monkeypatch):
    monkeypatch.setitem(
        provider_config._OVERRIDES,
        ("minimax", "tts"),
        {
            "provider": "minimax",
            "capability": "tts",
            "enabled": True,
            "api_key": "mm-key",
            "base_url": "https://api.minimax.io/v1",
            "default_model": "speech-2.6-hd",
            "config": {},
            "last_test_status": "success",
        },
    )
    get_tts_provider.cache_clear()
    provider = get_tts_provider("minimax")
    assert isinstance(provider, MiniMaxTTSProvider)
    assert provider.api_key == "mm-key"
    assert provider.api_root == "https://api.minimax.io"
    assert provider.model == "speech-2.6-hd"
    get_tts_provider.cache_clear()


def test_minimax_tts_ignores_legacy_tencent_voice_as_model():
    provider = MiniMaxTTSProvider(api_key="mm-key", model="101001")

    assert provider.model == "speech-2.6-hd"


@pytest.mark.asyncio
async def test_minimax_tts_decodes_hex_audio(monkeypatch):
    client = MiniMaxTTSProvider(api_key="mm-key", model="speech-2.6-hd")
    payload = {
        "data": {"audio": b"ID3fake".hex()},
        "extra_info": {"audio_length": 1800},
        "trace_id": "trace-1",
        "base_resp": {"status_code": 0, "status_msg": "success"},
    }

    class _Response:
        status_code = 200
        text = "{}"

        def json(self):
            return payload

    class _Client:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, headers=None, json=None):
            assert url.endswith("/v1/t2a_v2")
            assert json["model"] == "speech-2.6-hd"
            assert json["voice_setting"]["voice_id"] == "female-shaonv"
            assert headers["Authorization"] == "Bearer mm-key"
            return _Response()

    monkeypatch.setattr("boombuble.tts.minimax.httpx.AsyncClient", _Client)
    result = await client.synthesize("旁白文案", voice_id="female-shaonv")
    assert result.provider == "minimax"
    assert result.extension == "mp3"
    assert result.audio_bytes == b"ID3fake"
    assert result.voice_id == "female-shaonv"
    assert result.duration_sec == 1.8
