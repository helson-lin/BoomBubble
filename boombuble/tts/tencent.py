"""Tencent Cloud TTS (精品音色) — TextToVoice API.

Docs: https://cloud.tencent.com/document/product/1073/37995
Auth: TC3-HMAC-SHA256
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import time
import uuid
import wave
from datetime import UTC, datetime
from typing import Any

import httpx

from boombuble.logging_setup import get_logger
from boombuble.tts.base import TTSProvider, TTSResult

log = get_logger(__name__)

# Real-time TextToVoice practical limit (~150 Chinese chars). Split above this.
_MAX_CHARS = 140


def _sha256_hex(data: bytes | str) -> str:
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def _hmac_sha256(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def _tc3_authorization(
    *,
    secret_id: str,
    secret_key: str,
    service: str,
    host: str,
    action: str,
    version: str,
    region: str,
    payload: str,
    timestamp: int,
) -> dict[str, str]:
    """Build TC3-HMAC-SHA256 headers for Tencent Cloud API."""
    date = datetime.fromtimestamp(timestamp, tz=UTC).strftime("%Y-%m-%d")
    http_request_method = "POST"
    canonical_uri = "/"
    canonical_querystring = ""
    ct = "application/json; charset=utf-8"
    canonical_headers = f"content-type:{ct}\nhost:{host}\n"
    signed_headers = "content-type;host"
    hashed_request_payload = _sha256_hex(payload)
    canonical_request = (
        f"{http_request_method}\n"
        f"{canonical_uri}\n"
        f"{canonical_querystring}\n"
        f"{canonical_headers}\n"
        f"{signed_headers}\n"
        f"{hashed_request_payload}"
    )
    credential_scope = f"{date}/{service}/tc3_request"
    string_to_sign = (
        "TC3-HMAC-SHA256\n"
        f"{timestamp}\n"
        f"{credential_scope}\n"
        f"{_sha256_hex(canonical_request)}"
    )
    secret_date = _hmac_sha256(("TC3" + secret_key).encode("utf-8"), date)
    secret_service = _hmac_sha256(secret_date, service)
    secret_signing = _hmac_sha256(secret_service, "tc3_request")
    signature = hmac.new(
        secret_signing, string_to_sign.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    authorization = (
        "TC3-HMAC-SHA256 "
        f"Credential={secret_id}/{credential_scope}, "
        f"SignedHeaders={signed_headers}, "
        f"Signature={signature}"
    )
    return {
        "Authorization": authorization,
        "Content-Type": ct,
        "Host": host,
        "X-TC-Action": action,
        "X-TC-Timestamp": str(timestamp),
        "X-TC-Version": version,
        "X-TC-Region": region,
    }


def _wav_duration_sec(audio: bytes) -> float | None:
    try:
        with wave.open(io.BytesIO(audio), "rb") as wf:
            frames = wf.getnframes()
            rate = wf.getframerate()
            if rate <= 0:
                return None
            return frames / float(rate)
    except Exception:  # noqa: BLE001
        return None


def _merge_wav_bytes(chunks: list[bytes]) -> bytes:
    """Merge multiple WAV blobs into one (same format required)."""
    if len(chunks) == 1:
        return chunks[0]
    params = None
    frames = b""
    for raw in chunks:
        with wave.open(io.BytesIO(raw), "rb") as wf:
            p = (wf.getnchannels(), wf.getsampwidth(), wf.getframerate())
            if params is None:
                params = p
            elif p != params:
                raise RuntimeError(f"WAV format mismatch: {p} vs {params}")
            frames += wf.readframes(wf.getnframes())
    assert params is not None
    out = io.BytesIO()
    with wave.open(out, "wb") as wf:
        wf.setnchannels(params[0])
        wf.setsampwidth(params[1])
        wf.setframerate(params[2])
        wf.writeframes(frames)
    return out.getvalue()


def _split_text(text: str, max_chars: int = _MAX_CHARS) -> list[str]:
    text = text.strip()
    if not text:
        return []
    if len(text) <= max_chars:
        return [text]
    # Prefer sentence boundaries
    seps = "。！？；\n.!?;"
    parts: list[str] = []
    buf = ""
    for ch in text:
        buf += ch
        if ch in seps and len(buf) >= 8:
            parts.append(buf.strip())
            buf = ""
        elif len(buf) >= max_chars:
            parts.append(buf.strip())
            buf = ""
    if buf.strip():
        parts.append(buf.strip())
    # Second pass: hard split still-too-long pieces
    final: list[str] = []
    for p in parts:
        if len(p) <= max_chars:
            final.append(p)
            continue
        for i in range(0, len(p), max_chars):
            final.append(p[i : i + max_chars])
    return [p for p in final if p]


class TencentTTSProvider(TTSProvider):
    name = "tencent"

    def __init__(
        self,
        *,
        secret_id: str,
        secret_key: str,
        voice_type: int = 101001,
        region: str = "ap-guangzhou",
        codec: str = "wav",
        sample_rate: int = 16000,
        speed: float = 0.0,
        volume: float = 0.0,
        project_id: int = 0,
        timeout_sec: float = 60.0,
    ) -> None:
        self.secret_id = secret_id
        self.secret_key = secret_key
        self.voice_type = voice_type
        self.region = region
        # wav is easier to merge without ffmpeg for multi-segment
        self.codec = codec if codec in ("wav", "mp3", "pcm") else "wav"
        self.sample_rate = sample_rate
        self.speed = speed
        self.volume = volume
        self.project_id = project_id
        self.timeout_sec = timeout_sec
        self.host = "tts.tencentcloudapi.com"
        self.service = "tts"
        self.version = "2019-08-23"
        self.action = "TextToVoice"
        self.max_retries = 3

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
        parts = _split_text(text)
        if not parts:
            raise ValueError("empty TTS text")
        return await self._synthesize_parts(
            parts,
            full_text=text,
            voice_id=voice_id,
            speed=speed,
            volume=volume,
            emotion=emotion,
            emotion_intensity=emotion_intensity,
        )

    async def synthesize_script(
        self,
        segments: list[str],
        *,
        voice_id: str | None = None,
        speed: float | None = None,
        volume: float | None = None,
        pitch: float | None = None,
        emotion: str | None = None,
        emotion_intensity: int | None = None,
    ) -> TTSResult:
        cleaned = [s.strip() for s in segments if s and s.strip()]
        if not cleaned:
            raise ValueError("empty TTS script segments")
        # Per-line synthesis is more resilient (smaller payloads) for short-video scripts.
        parts: list[str] = []
        for seg in cleaned:
            parts.extend(_split_text(seg))
        full = "。".join(cleaned).replace("。。", "。")
        return await self._synthesize_parts(
            parts,
            full_text=full,
            voice_id=voice_id,
            speed=speed,
            volume=volume,
            emotion=emotion,
            emotion_intensity=emotion_intensity,
        )

    async def _synthesize_parts(
        self,
        parts: list[str],
        *,
        full_text: str,
        voice_id: str | None,
        speed: float | None,
        volume: float | None,
        emotion: str | None,
        emotion_intensity: int | None,
    ) -> TTSResult:
        if len(parts) == 1:
            return await self._text_to_voice(
                parts[0],
                voice_id=voice_id,
                speed=speed,
                volume=volume,
                emotion=emotion,
                emotion_intensity=emotion_intensity,
            )

        results: list[TTSResult] = []
        for i, part in enumerate(parts):
            log.info("tencent_tts_segment", index=i + 1, total=len(parts), chars=len(part))
            results.append(
                await self._text_to_voice(
                    part,
                    voice_id=voice_id,
                    speed=speed,
                    volume=volume,
                    emotion=emotion,
                    emotion_intensity=emotion_intensity,
                    force_codec="wav",
                )
            )
        merged = _merge_wav_bytes([r.audio_bytes for r in results])
        duration = _wav_duration_sec(merged)
        voice = voice_id or str(self.voice_type)
        return TTSResult(
            audio_bytes=merged,
            content_type="audio/wav",
            extension="wav",
            provider=self.name,
            voice_id=voice,
            text=full_text,
            duration_sec=duration,
            meta={
                "segments": len(parts),
                "codec": "wav",
                "sample_rate": self.sample_rate,
                "voice_type": int(voice) if str(voice).isdigit() else self.voice_type,
            },
        )

    async def _text_to_voice(
        self,
        text: str,
        *,
        voice_id: str | None = None,
        speed: float | None = None,
        volume: float | None = None,
        emotion: str | None = None,
        emotion_intensity: int | None = None,
        force_codec: str | None = None,
    ) -> TTSResult:
        if not self.secret_id or not self.secret_key:
            raise RuntimeError(
                "Tencent TTS credentials missing. "
                "Set TENCENT_SECRET_ID / TENCENT_SECRET_KEY in .env"
            )
        codec = force_codec or self.codec
        try:
            vt = int(voice_id) if voice_id else self.voice_type
        except (TypeError, ValueError):
            vt = self.voice_type

        body: dict[str, Any] = {
            "Text": text,
            "SessionId": str(uuid.uuid4()),
            "VoiceType": vt,
            "Codec": codec,
            "SampleRate": self.sample_rate,
            "Speed": float(self.speed if speed is None else speed),
            "Volume": float(self.volume if volume is None else volume),
            "ProjectId": self.project_id,
            "ModelType": 1,
        }
        if emotion:
            body["EmotionCategory"] = emotion
            body["EmotionIntensity"] = max(50, min(200, int(emotion_intensity or 100)))
            body["EmotionIntensity"] = max(50, min(200, int(emotion_intensity or 100)))
        payload = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
        timestamp = int(time.time())
        headers = _tc3_authorization(
            secret_id=self.secret_id,
            secret_key=self.secret_key,
            service=self.service,
            host=self.host,
            action=self.action,
            version=self.version,
            region=self.region,
            payload=payload,
            timestamp=timestamp,
        )
        url = f"https://{self.host}"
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
                    resp = await client.post(
                        url, headers=headers, content=payload.encode("utf-8")
                    )
                try:
                    data = resp.json()
                except Exception:  # noqa: BLE001
                    raise RuntimeError(
                        f"Tencent TTS non-JSON response: {resp.text[:300]}"
                    ) from None
                if resp.status_code >= 400:
                    raise RuntimeError(f"Tencent TTS HTTP {resp.status_code}: {data}")
                break
            except (httpx.TransportError, httpx.TimeoutException) as exc:
                last_exc = exc
                log.warning(
                    "tencent_tts_retry",
                    attempt=attempt,
                    error=f"{type(exc).__name__}: {exc!r}",
                    chars=len(text),
                )
                if attempt >= self.max_retries:
                    raise RuntimeError(
                        f"Tencent TTS network failed after {self.max_retries} tries: "
                        f"{type(exc).__name__}: {exc!r}"
                    ) from exc
                # Refresh timestamp/signature for retry
                timestamp = int(time.time())
                headers = _tc3_authorization(
                    secret_id=self.secret_id,
                    secret_key=self.secret_key,
                    service=self.service,
                    host=self.host,
                    action=self.action,
                    version=self.version,
                    region=self.region,
                    payload=payload,
                    timestamp=timestamp,
                )

        if data is None:
            raise RuntimeError(f"Tencent TTS failed: {last_exc!r}")

        # ErrorResponse
        if "Response" not in data:
            raise RuntimeError(f"Tencent TTS unexpected body: {data}")
        response = data["Response"]
        if "Error" in response:
            err = response["Error"]
            raise RuntimeError(
                f"Tencent TTS error {err.get('Code')}: {err.get('Message')}"
            )
        audio_b64 = response.get("Audio")
        if not audio_b64:
            raise RuntimeError(f"Tencent TTS missing Audio field: {response}")

        audio_bytes = base64.b64decode(audio_b64)
        content_type = {
            "mp3": "audio/mpeg",
            "wav": "audio/wav",
            "pcm": "audio/L16",
        }.get(codec, "application/octet-stream")
        duration = _wav_duration_sec(audio_bytes) if codec == "wav" else None
        # rough estimate for mp3: ~chars * 0.18s (Chinese)
        if duration is None:
            duration = max(1.0, len(text) * 0.18)

        log.info(
            "tencent_tts_ok",
            chars=len(text),
            codec=codec,
            voice_type=vt,
            bytes=len(audio_bytes),
        )
        return TTSResult(
            audio_bytes=audio_bytes,
            content_type=content_type,
            extension=codec if codec != "pcm" else "pcm",
            provider=self.name,
            voice_id=str(vt),
            text=text,
            duration_sec=duration,
            meta={
                "session_id": response.get("SessionId"),
                "request_id": response.get("RequestId"),
                "codec": codec,
                "sample_rate": self.sample_rate,
                "voice_type": vt,
            },
        )
