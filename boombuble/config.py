"""Application settings (pydantic-settings)."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# 火山方舟（豆包）OpenAI 兼容默认入口
DEFAULT_VOLC_LLM_BASE_URL = "https://ark.cn-beijing.volces.com/api/v3"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "dev"
    log_level: str = "INFO"
    api_host: str = "0.0.0.0"
    api_port: int = 8000

    database_url: str = (
        "postgresql+asyncpg://boombuble:boombuble@localhost:15432/boombuble"
    )
    redis_url: str = "redis://localhost:16379/0"

    storage_backend: Literal["local", "s3"] = "local"
    storage_local_root: str = "./data/storage"
    s3_endpoint_url: str | None = "http://localhost:9000"
    s3_access_key: str = "minioadmin"
    s3_secret_key: str = "minioadmin"
    s3_bucket: str = "boombuble"
    s3_region: str = "us-east-1"

    # LLM: volcengine (default) | openai_compatible
    llm_provider: Literal["volcengine", "openai_compatible"] = "volcengine"
    # Generic OpenAI-compatible fields (resolved from provider-specific below)
    llm_base_url: str = DEFAULT_VOLC_LLM_BASE_URL
    llm_api_key: str = ""
    llm_model: str = ""  # 方舟推理接入点 ID，如 ep-xxxxxxxx
    # Gateway (Cloudflare) often returns 524 if origin > ~100s; keep read generous
    llm_timeout_sec: float = 180.0
    llm_temperature: float = 0.4
    llm_max_retries: int = Field(default=3, ge=0)
    # HTTP-layer retries inside OpenAI-compatible client (524/502/timeout)
    llm_http_retries: int = Field(default=3, ge=1, le=6)

    # 火山方舟专用（优先于通用 LLM_*）
    volc_llm_api_key: str = ""
    volc_llm_base_url: str = DEFAULT_VOLC_LLM_BASE_URL
    volc_llm_model: str = ""  # 接入点 ep-xxx 或模型名

    # TTS 默认关闭：Seedance 等视频模型可 generate_audio 自带声音，口播非流水线必须
    # 设 TTS_ENABLED=true 时走腾讯云等 TTS，并在成片阶段混入口播
    tts_enabled: bool = False
    # TTS: tencent (default, 精品音色) | volcengine | aliyun | edge | none
    tts_provider: Literal["tencent", "volcengine", "aliyun", "edge", "none"] = "tencent"
    tts_allow_edge_fallback: bool = False
    tts_timeout_sec: float = 120.0

    # 腾讯云 TTS（精品音色套餐）
    tencent_secret_id: str = ""
    tencent_secret_key: str = ""
    tencent_tts_voice_type: int = 101001  # 智瑜（女，精品）
    tencent_tts_region: str = "ap-guangzhou"
    tencent_tts_codec: str = "wav"  # wav 便于分段合并；可改 mp3
    tencent_tts_sample_rate: int = 16000
    tencent_tts_speed: float = 0.0  # [-2, 2]
    tencent_tts_volume: float = 0.0  # [-10, 10]
    tencent_tts_project_id: int = 0
    # 口播字数对齐：中文约 3.5–4 字/秒；20s≈70–80 字
    tts_chars_per_sec: float = Field(default=3.8, ge=2.5, le=5.0)

    volc_tts_app_id: str = ""
    volc_tts_access_token: str = ""
    volc_tts_cluster: str = ""
    aliyun_tts_access_key_id: str = ""
    aliyun_tts_access_key_secret: str = ""
    aliyun_tts_app_key: str = ""

    # 火山方舟 生图 / 视频（Seedream / Seedance）
    # API Key 默认复用 VOLC_LLM_API_KEY / VOLC_ARK_API_KEY
    volc_ark_api_key: str = ""
    volc_ark_base_url: str = DEFAULT_VOLC_LLM_BASE_URL
    image_provider: Literal["volcengine", "demo"] = "volcengine"
    video_provider: Literal["volcengine", "demo"] = "volcengine"
    # Seedream 5.0 lite 控制台显示名 Doubao-Seedream-5.0-lite
    volc_image_model: str = "doubao-seedream-5-0-lite-260128"
    # 控制台显示名 Doubao-Seedance-2.0-mini
    volc_video_model: str = "doubao-seedance-2-0-mini-260615"
    volc_image_size: str = "1440x2560"  # 9:16 portrait for short video
    volc_image_timeout_sec: float = 180.0
    # 商品图一致性：
    # hybrid=特写/证据/CTA 用用户原图锁定，场景镜才 Seedream 多角度参考生图（推荐）
    # strict=全部用原图 letterbox，不 AI 重绘产品
    # creative=全部 Seedream i2i（易偏移）
    image_fidelity_mode: Literal["hybrid", "strict", "creative"] = "hybrid"
    # HTTP read timeout for create/query (Seedance can be slow under load)
    volc_video_timeout_sec: float = 600.0  # 10 minutes
    volc_video_poll_interval_sec: float = 5.0
    # Total wait for one Seedance task to finish
    volc_video_poll_timeout_sec: float = 600.0  # 10 minutes
    # Seedance 2.0 mini supports 4–15s per clip (clamped in render agent)
    volc_video_duration_sec: int = 10
    volc_video_ratio: str = "9:16"
    volc_video_resolution: str = "720p"
    # 视频模型原生有声：None=自动（TTS 关则 true，TTS 开则 false 避免双音轨）
    volc_video_generate_audio: bool | None = None
    # Cost control: max images / i2v clips per job
    volc_max_images: int = Field(default=3, ge=1, le=8)
    # Default 3 clips so ~30s visual when duration=10 (matches 15–30s product video)
    volc_max_video_clips: int = Field(default=3, ge=0, le=6)

    default_duration_sec: int = 20
    default_variant_count: int = 3
    render_width: int = 1080
    render_height: int = 1920

    # Job pipeline
    max_task_retries: int = Field(default=2, ge=0)

    @model_validator(mode="after")
    def _resolve_llm_for_provider(self) -> "Settings":
        """When provider is volcengine, prefer VOLC_LLM_* then fall back to LLM_*."""
        if self.llm_provider == "volcengine":
            if self.volc_llm_api_key:
                self.llm_api_key = self.volc_llm_api_key
            if self.volc_llm_base_url:
                self.llm_base_url = self.volc_llm_base_url
            elif not self.llm_base_url or "openai.com" in self.llm_base_url:
                self.llm_base_url = DEFAULT_VOLC_LLM_BASE_URL
            if self.volc_llm_model:
                self.llm_model = self.volc_llm_model
        return self

    def resolved_llm(self) -> tuple[str, str, str]:
        """Return (base_url, api_key, model) after provider resolution."""
        return self.llm_base_url.rstrip("/"), self.llm_api_key, self.llm_model


@lru_cache
def get_settings() -> Settings:
    return Settings()
