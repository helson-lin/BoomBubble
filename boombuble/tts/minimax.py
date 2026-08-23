"""MiniMax T2A (text-to-audio) provider.

Docs: https://platform.minimaxi.com/docs/api-reference/speech-t2a-intro
"""

from __future__ import annotations

from typing import Any

import httpx

from boombuble.logging_setup import get_logger
from boombuble.tts.base import TTSProvider, TTSResult
from boombuble.tts.tencent import _split_text

log = get_logger(__name__)

_MAX_CHARS = 5000
_DEFAULT_VOICE = "female-shaonv"
_DEFAULT_MODEL = "speech-2.6-hd"


def _resolve_model(model: str | None) -> str:
    """Keep legacy Tencent voice ids out of MiniMax's model field.

    Older TTS settings used the Tencent voice id (for example ``101001``)
    as the generic ``default_model`` value.  If the provider is later
    switched to MiniMax, that stale value is otherwise sent to ``t2a_v2``
    and MiniMax returns ``invalid params``.
    """

    candidate = (model or "").strip()
    if not candidate or candidate.isdigit():
        return _DEFAULT_MODEL
    return candidate


class MiniMaxTTSProvider(TTSProvider):
    name = "minimax"

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://api.minimax.io",
        model: str = _DEFAULT_MODEL,
        timeout_sec: float = 120.0,
    ) -> None:
        self.api_key = api_key
        root = (base_url or "https://api.minimax.io").rstrip("/")
        self.api_root = root[:-3] if root.endswith("/v1") else root
        self.model = _resolve_model(model)
        self.timeout_sec = timeout_sec
        self.max_retries = 3

    def _headers(self) -> dict[str, str]:
        if not self.api_key:
            raise RuntimeError("MiniMax TTS API key missing")
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    async def synthesize(
        self,
        text: str,
        *,
        voice_id: str | None = None,
        speed: float | None = None,
        volume: float | None = None,
        pitch: float | None = None,
        emotion: str | None = None,
        emotion_intensity: int | None = None,
    ) -> TTSResult:
        parts = _split_text(text, max_chars=_MAX_CHARS)
        if not parts:
            raise ValueError("empty TTS text")
        chunks: list[bytes] = []
        last: dict[str, Any] = {}
        voice = (voice_id or "").strip() or _DEFAULT_VOICE
        for index, part in enumerate(parts):
            result = await self._t2a(
                part,
                voice_id=voice,
                speed=speed,
                volume=volume,
                pitch=pitch,
                emotion=emotion,
            )
            chunks.append(result.audio_bytes)
            last = result.meta
            log.info(
                "minimax_tts_segment",
                index=index + 1,
                total=len(parts),
                chars=len(part),
                bytes=len(result.audio_bytes),
            )
        audio = b"".join(chunks)
        duration = None
        if isinstance(last.get("audio_length"), (int, float)) and len(parts) == 1:
            duration = float(last["audio_length"]) / 1000.0
        if duration is None:
            duration = max(1.0, len(text) * 0.18)
        return TTSResult(
            audio_bytes=audio,
            content_type="audio/mpeg",
            extension="mp3",
            provider=self.name,
            voice_id=voice,
            text=text,
            duration_sec=duration,
            meta={
                "model": self.model,
                "segments": len(parts),
                "trace_id": last.get("trace_id"),
            },
        )

    async def _t2a(
        self,
        text: str,
        *,
        voice_id: str,
        speed: float | None,
        volume: float | None,
        pitch: float | None,
        emotion: str | None,
    ) -> TTSResult:
        body: dict[str, Any] = {
            "model": self.model,
            "text": text,
            "stream": False,
            "output_format": "hex",
            "voice_setting": {
                "voice_id": voice_id,
                # MiniMax currently validates these fields as int64 even
                # though the public examples describe them as numbers.
                "speed": 1 if speed is None else int(round(speed)),
                "vol": 1 if volume is None else int(round(volume)),
                "pitch": 0 if pitch is None else int(round(pitch)),
            },
            "audio_setting": {
                "sample_rate": 32000,
                "bitrate": 128000,
                "format": "mp3",
                "channel": 1,
            },
        }
        if emotion:
            body["voice_setting"]["emotion"] = emotion
        timeout = httpx.Timeout(
            connect=15.0,
            read=float(self.timeout_sec),
            write=30.0,
            pool=15.0,
        )
        last_exc: Exception | None = None
        data: Any = None
        for attempt in range(1, self.max_retries + 1):
            try:
                async with httpx.AsyncClient(timeout=timeout) as client:
                    response = await client.post(
                        f"{self.api_root}/v1/t2a_v2",
                        headers=self._headers(),
                        json=body,
                    )
                try:
                    data = response.json()
                except Exception as exc:  # noqa: BLE001
                    raise RuntimeError(
                        f"MiniMax TTS non-JSON HTTP {response.status_code}: "
                        f"{response.text[:300]}"
                    ) from exc
                if response.status_code >= 400:
                    raise RuntimeError(f"MiniMax TTS HTTP {response.status_code}: {data}")
                break
            except (httpx.TransportError, httpx.TimeoutException) as exc:
                last_exc = exc
                log.warning(
                    "minimax_tts_retry",
                    attempt=attempt,
                    error=f"{type(exc).__name__}: {exc!r}",
                )
                if attempt >= self.max_retries:
                    raise RuntimeError(
                        f"MiniMax TTS network failed after {self.max_retries} tries: "
                        f"{type(exc).__name__}: {exc!r}"
                    ) from exc
        if data is None:
            raise RuntimeError(f"MiniMax TTS failed: {last_exc!r}")
        if not isinstance(data, dict):
            raise RuntimeError(f"MiniMax TTS unexpected body: {type(data)}")
        base_resp = data.get("base_resp")
        if isinstance(base_resp, dict) and int(base_resp.get("status_code") or 0) != 0:
            raise RuntimeError(
                f"MiniMax TTS error {base_resp.get('status_code')}: "
                f"{base_resp.get('status_msg')}"
            )
        payload = data.get("data") if isinstance(data.get("data"), dict) else {}
        audio_hex = str(payload.get("audio") or "").strip()
        if not audio_hex:
            raise RuntimeError(f"MiniMax TTS missing audio: {data}")
        try:
            audio_bytes = bytes.fromhex(audio_hex)
        except ValueError as exc:
            raise RuntimeError("MiniMax TTS returned invalid audio hex") from exc
        extra = data.get("extra_info") if isinstance(data.get("extra_info"), dict) else {}
        return TTSResult(
            audio_bytes=audio_bytes,
            content_type="audio/mpeg",
            extension="mp3",
            provider=self.name,
            voice_id=voice_id,
            text=text,
            duration_sec=None,
            meta={
                "trace_id": data.get("trace_id"),
                "audio_length": extra.get("audio_length"),
                "audio_sample_rate": extra.get("audio_sample_rate"),
            },
        )
