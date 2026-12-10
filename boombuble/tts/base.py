"""TTS provider contract."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class TTSResult:
    audio_bytes: bytes
    content_type: str  # audio/mpeg | audio/wav
    extension: str  # mp3 | wav
    provider: str
    voice_id: str
    text: str
    duration_sec: float | None = None
    meta: dict[str, Any] = field(default_factory=dict)


class TTSProvider(ABC):
    name: str

    @abstractmethod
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
        """Synthesize speech for a single text segment (respect provider length limits)."""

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
        """Default: join short segments; providers may override for long form."""
        text = "，".join(s.strip() for s in segments if s and s.strip())
        if not text:
            raise ValueError("empty TTS text")
        return await self.synthesize(
            text,
            voice_id=voice_id,
            speed=speed,
            volume=volume,
            pitch=pitch,
            emotion=emotion,
            emotion_intensity=emotion_intensity,
        )
