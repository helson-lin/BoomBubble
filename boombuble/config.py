"""Application settings (pydantic-settings)."""

from functools import lru_cache
from typing import Literal

from pydantic import AliasChoices, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# 火山方舟（豆包）OpenAI 兼容默认入口
DEFAULT_VOLC_LLM_BASE_URL = "https://ark.cn-beijing.volces.com/api/v3"
_PRODUCTION_ENVS = {"prod", "production"}
_INSECURE_AUTH_PASSWORDS = {"boombuble-dev", "change-this-before-deploy"}
_INSECURE_AUTH_SECRETS = {
    "boombuble-local-session-secret-change-me",
    "generate-a-long-random-value-before-deploy",
}
_INSECURE_PROVIDER_SECRETS = {
    "",
    "generate-a-different-long-random-value-before-deploy",
}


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

    # Initial dashboard admin only. After the first user is created, authentication
    # reads users from the database and these values are no longer used for login.
    auth_username: str = "admin"
    auth_password: str = "boombuble-dev"
    auth_secret: str = "boombuble-local-session-secret-change-me"
    # Keep this explicit so HTTP-only deployments can opt out of Secure cookies;
    # production deployments should enable it when served over HTTPS.
    auth_cookie_secure: bool | None = None
    auth_session_ttl_sec: int = Field(default=60 * 60 * 24 * 7, ge=300, le=60 * 60 * 24 * 30)
    auth_login_window_sec: int = Field(default=15 * 60, ge=60, le=24 * 60 * 60)
    auth_login_max_failures: int = Field(default=10, ge=3, le=100)
    # Cloudflare Turnstile is enabled when a server-side secret is configured.
    # The public site key is injected into the dashboard build separately.
    turnstile_secret_key: str = ""
    # Used to encrypt provider credentials stored by the admin console. When
    # omitted, the session secret is used as a compatibility fallback.
    provider_config_secret: str = ""
    cors_origins: str = (
        "http://localhost:5180,http://127.0.0.1:5180,"
        "http://localhost:5173,http://127.0.0.1:5173,"
        "http://localhost:5174,http://127.0.0.1:5174,"
        "http://localhost:3000,http://127.0.0.1:3000,"
        "http://localhost:5667,http://127.0.0.1:5667"
    )

    database_url: str = (
        "postgresql+asyncpg://boombuble:boombuble@localhost:15432/boombuble"
    )
    redis_url: str = "redis://localhost:16379/0"
    canvas_project_concurrency: int = Field(default=2, ge=1)
    canvas_task_max_attempts: int = Field(default=3, ge=1)

    storage_backend: Literal["local", "s3", "r2"] = "local"
    storage_local_root: str = "./data/storage"
    s3_endpoint_url: str | None = "http://localhost:9000"
    s3_access_key: str = "minioadmin"
    s3_secret_key: str = "minioadmin"
    s3_bucket: str = "boombuble"
    s3_region: str = "us-east-1"
    # OSS requires virtual-hosted requests. ``auto`` keeps the existing
    # path-style default for local MinIO and other S3-compatible endpoints.
    s3_addressing_style: Literal["auto", "virtual", "path"] = "auto"

    # Cloudflare R2 (S3-compatible; switch vendor by changing storage_backend +
    # the matching credentials block — no code change needed).
    r2_account_id: str = ""
    r2_endpoint_url: str | None = None
    r2_access_key: str = ""
    r2_secret_key: str = ""
    r2_bucket: str = "boombuble"

    # Public access base URL for object storage (e.g. R2 custom domain
    # "https://media.example.com"). When set, uploaded objects persist this
    # HTTPS prefix instead of s3://. Aliyun OSS can also derive
    # https://{bucket}.{endpoint-host}/{key} without this setting.
    storage_public_base_url: str = ""

    @property
    def r2_endpoint(self) -> str:
        if self.r2_endpoint_url:
            return self.r2_endpoint_url
        return (
            f"https://{self.r2_account_id}.r2.cloudflarestorage.com"
            if self.r2_account_id
            else ""
        )

    # LLM channels. Each channel currently exposes an OpenAI-compatible
    # multimodal Chat Completions endpoint. Provider-specific fields keep the
    # credentials for model channels separate from Tencent TTS credentials and
    # Volcengine image/video credentials.
    llm_provider: Literal[
        "volcengine",
        "tencent",
        "newapi",
        "apimart",
        "minimax",
        "deepseek",
        "openai_compatible",
    ] = "volcengine"
    # Generic fields remain the fallback for a custom OpenAI-compatible gateway.
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""  # 方舟推理接入点 ID，如 ep-xxxxxxxx
    # Gateway (Cloudflare) often returns 524 if origin > ~100s; keep read generous
    llm_timeout_sec: float = 180.0
    llm_temperature: float = 0.4
    llm_max_retries: int = Field(default=3, ge=0)
    # ReAct safety ceiling. Normal runs should stop by task completion or a
    # loop guard; this is only a last-resort cost/runaway protection.
    react_max_steps: int = Field(default=32, ge=8, le=64)
    # Interactive Agent decisions must fail visibly instead of holding an SSE
    # turn open for the full provider retry budget.
    react_step_timeout_sec: float = Field(default=75.0, ge=10.0, le=300.0)
    # Hard per-turn ceiling for provider-backed canvas calls. Reaching it asks
    # the user to continue in a fresh turn instead of silently growing spend.
    react_max_media_runs: int = Field(default=4, ge=1, le=20)
    # ``unlimited`` is an administrator opt-out from all Agent cost gates:
    # no LLM/media estimate, media-output ceiling, or cost confirmation.
    # Permission and destructive-operation approvals remain enforced.
    react_cost_mode: Literal["limited", "unlimited"] = "limited"
    # In limited mode, known estimated spend above this amount requires an
    # explicit chat confirmation before the provider task is enqueued.
    react_cost_confirmation_cny: float = Field(default=5.0, ge=0.0, le=10000.0)
    # A crashed stream must not block the project forever. A newer turn may
    # expire a run older than this lease before acquiring the project slot.
    react_run_lease_sec: int = Field(default=3600, ge=120, le=21600)
    react_task_wait_timeout_sec: float = Field(default=120.0, ge=10.0, le=3600.0)
    react_task_poll_interval_sec: float = Field(default=2.0, ge=0.25, le=30.0)
    # HTTP-layer retries inside OpenAI-compatible client (524/502/timeout)
    llm_http_retries: int = Field(default=3, ge=1, le=6)

    # 火山方舟专用（优先于通用 LLM_*）
    volc_llm_api_key: str = ""
    volc_llm_base_url: str = DEFAULT_VOLC_LLM_BASE_URL
    volc_llm_model: str = ""  # 接入点 ep-xxx 或模型名

    # 腾讯混元 OpenAI-compatible 多模态接口。不要复用 TENCENT_SECRET_ID /
    # TENCENT_SECRET_KEY，它们属于腾讯云 TTS 的另一套鉴权协议。
    tencent_llm_api_key: str = Field(
        default="",
        validation_alias=AliasChoices(
            "TENCENT_LLM_API_KEY", "TENCENT_API_KEY", "HUNYUAN_API_KEY"
        ),
    )
    tencent_llm_base_url: str = Field(
        default="https://api.hunyuan.cloud.tencent.com/v1",
        validation_alias=AliasChoices("TENCENT_LLM_BASE_URL", "HUNYUAN_BASE_URL"),
    )
    tencent_llm_model: str = Field(
        default="hunyuan-vision",
        validation_alias=AliasChoices("TENCENT_LLM_MODEL", "HUNYUAN_MODEL"),
    )

    # NewAPI / New-API 网关通常由部署方自行决定上游，因此地址和模型留空。
    newapi_llm_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("NEWAPI_LLM_API_KEY", "NEWAPI_API_KEY"),
    )
    newapi_llm_base_url: str = Field(
        default="",
        validation_alias=AliasChoices("NEWAPI_LLM_BASE_URL", "NEWAPI_BASE_URL"),
    )
    newapi_llm_model: str = Field(
        default="",
        validation_alias=AliasChoices("NEWAPI_LLM_MODEL", "NEWAPI_MODEL"),
    )

    # APIMart exposes OpenAI-compatible chat plus unified asynchronous image
    # and video generation endpoints under the same API key.
    apimart_api_key: str = ""
    apimart_base_url: str = "https://api.apimart.ai/v1"
    apimart_llm_model: str = "gpt-5"
    apimart_image_model: str = "gpt-image-2"
    apimart_video_model: str = "doubao-seedance-2.0"
    apimart_poll_timeout_sec: float = 1200.0
    apimart_task_query_retries: int = Field(default=3, ge=0, le=8)

    # MiniMax OpenAI-compatible 多模态 Chat Completions endpoint。
    minimax_llm_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("MINIMAX_LLM_API_KEY", "MINIMAX_API_KEY"),
    )
    minimax_llm_base_url: str = Field(
        default="https://api.minimax.io/v1",
        validation_alias=AliasChoices("MINIMAX_LLM_BASE_URL", "MINIMAX_BASE_URL"),
    )
    minimax_llm_model: str = Field(
        default="MiniMax-M3",
        validation_alias=AliasChoices("MINIMAX_LLM_MODEL", "MINIMAX_MODEL"),
    )

    # DeepSeek OpenAI-compatible endpoint. The model id remains configurable so
    # deployments can move from legacy deepseek-chat to newer model ids.
    deepseek_llm_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("DEEPSEEK_LLM_API_KEY", "DEEPSEEK_API_KEY"),
    )
    deepseek_llm_base_url: str = Field(
        default="https://api.deepseek.com",
        validation_alias=AliasChoices("DEEPSEEK_LLM_BASE_URL", "DEEPSEEK_BASE_URL"),
    )
    deepseek_llm_model: str = Field(
        default="deepseek-chat",
        validation_alias=AliasChoices("DEEPSEEK_LLM_MODEL", "DEEPSEEK_MODEL"),
    )

    # TTS 默认关闭：Seedance 等视频模型可 generate_audio 自带声音，口播非流水线必须
    # 设 TTS_ENABLED=true 时走腾讯云等 TTS，并在成片阶段混入口播
    tts_enabled: bool = False
    # TTS: tencent (default, 精品音色) | volcengine | aliyun | edge | none
    tts_provider: Literal["tencent", "minimax", "volcengine", "aliyun", "edge", "none"] = "tencent"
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
    image_provider: Literal[
        "volcengine", "tencent", "newapi", "apimart", "minimax", "demo"
    ] = "volcengine"
    video_provider: Literal[
        "volcengine", "tencent", "apimart", "minimax", "demo"
    ] = "volcengine"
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

    # MiniMax native image/video generation. The API key/base URL are shared
    # with the MiniMax multimodal channel; models are separate capabilities.
    minimax_image_model: str = "image-01"
    minimax_video_model: str = "MiniMax-Hailuo-2.3-Fast"
    minimax_tts_model: str = "speech-2.6-hd"

    # NewAPI may expose an OpenAI-compatible /images/generations route. It is
    # opt-in through the same gateway settings and is not assumed to support
    # video because video APIs are not standardized across gateways.
    newapi_image_model: str = ""

    # Tencent TokenHub image generation uses a Bearer API key. Tencent video
    # uses the MPS API and the account Secret ID / Secret Key instead.
    tencent_image_api_key: str = ""
    tencent_tokenhub_base_url: str = "https://tokenhub.tencentmaas.com/v1"
    tencent_image_model: str = "hy-image-lite"
    # Legacy Tencent Cloud API 3.0 image endpoint remains an environment
    # fallback for existing deployments that use Secret ID / Secret Key.
    tencent_image_base_url: str = "https://hunyuan.tencentcloudapi.com"
    tencent_image_region: str = "ap-guangzhou"
    tencent_image_version: str = "2023-09-01"
    tencent_aiart_base_url: str = "https://aiart.tencentcloudapi.com"
    tencent_aiart_version: str = "2022-12-29"
    tencent_image_timeout_sec: float = 180.0
    tencent_video_base_url: str = "https://mps.tencentcloudapi.com"
    tencent_video_model: str = "kling-video-v3"
    tencent_video_region: str = "ap-guangzhou"
    tencent_video_version: str = "2019-06-12"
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

    @property
    def production_mode(self) -> bool:
        return self.app_env.strip().lower() in _PRODUCTION_ENVS

    @model_validator(mode="after")
    def _resolve_llm_for_provider(self) -> "Settings":
        """When provider is volcengine, prefer VOLC_LLM_* then fall back to LLM_*."""
        if self.production_mode:
            if self.auth_password in _INSECURE_AUTH_PASSWORDS or len(self.auth_password) < 12:
                raise ValueError("AUTH_PASSWORD must be changed in production")
            if self.auth_secret in _INSECURE_AUTH_SECRETS or len(self.auth_secret) < 32:
                raise ValueError("AUTH_SECRET must be a strong unique value in production")
            if (
                self.provider_config_secret in _INSECURE_PROVIDER_SECRETS
                or len(self.provider_config_secret) < 32
                or self.provider_config_secret == self.auth_secret
            ):
                raise ValueError(
                    "PROVIDER_CONFIG_SECRET must be a strong value distinct from AUTH_SECRET "
                    "in production"
                )
        if self.llm_provider == "volcengine":
            if self.volc_llm_api_key:
                self.llm_api_key = self.volc_llm_api_key
            self.llm_base_url = (
                self.volc_llm_base_url
                or self.llm_base_url
                or DEFAULT_VOLC_LLM_BASE_URL
            )
            if self.volc_llm_model:
                self.llm_model = self.volc_llm_model
        return self

    def resolved_llm(self, provider: str | None = None) -> tuple[str, str, str]:
        """Return ``(base_url, api_key, model)`` for one configured channel."""

        selected = (provider or self.llm_provider).strip().lower()
        if selected == "volcengine":
            base_url = (
                self.volc_llm_base_url
                or self.llm_base_url
                or DEFAULT_VOLC_LLM_BASE_URL
            )
            api_key = self.volc_llm_api_key or self.llm_api_key
            model = self.volc_llm_model or self.llm_model
        elif selected == "tencent":
            base_url = self.tencent_llm_base_url or self.llm_base_url
            api_key = self.tencent_llm_api_key or self.llm_api_key
            model = self.tencent_llm_model or self.llm_model
        elif selected == "newapi":
            base_url = self.newapi_llm_base_url or self.llm_base_url
            api_key = self.newapi_llm_api_key or self.llm_api_key
            model = self.newapi_llm_model or self.llm_model
        elif selected == "apimart":
            base_url = self.apimart_base_url
            api_key = self.apimart_api_key
            model = self.apimart_llm_model
        elif selected == "minimax":
            base_url = self.minimax_llm_base_url or self.llm_base_url
            api_key = self.minimax_llm_api_key or self.llm_api_key
            model = self.minimax_llm_model or self.llm_model
        elif selected == "deepseek":
            base_url = self.deepseek_llm_base_url or self.llm_base_url
            api_key = self.deepseek_llm_api_key or self.llm_api_key
            model = self.deepseek_llm_model or self.llm_model
        elif selected == "openai_compatible":
            base_url = self.llm_base_url
            api_key = self.llm_api_key
            model = self.llm_model
        else:
            raise ValueError(f"unsupported LLM provider: {selected}")
        return base_url.rstrip("/"), api_key, model


@lru_cache
def get_settings() -> Settings:
    return Settings()
