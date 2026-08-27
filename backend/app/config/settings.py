import logging
import sys
from typing import List, Union, Optional, Any
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration loaded from environment variables or .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Core App
    APP_NAME: str = "SafeCut Backend"
    APP_VERSION: str = "0.1.0"
    ENVIRONMENT: str = "development"
    DEBUG: bool = False
    LOG_LEVEL: str = "INFO"

    # Server Configuration
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    CORS_ORIGINS: Union[List[str], str] = ["*"]

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def assemble_cors_origins(cls, v: Any) -> List[str]:
        if isinstance(v, str):
            if v.startswith("[") and v.endswith("]"):
                try:
                    import json
                    return json.loads(v)
                except Exception:
                    pass
            return [i.strip() for i in v.split(",") if i.strip()]
        if isinstance(v, list):
            return v
        return ["*"]

    # Google Cloud / Vertex AI / Firestore Configuration
    GOOGLE_CLOUD_PROJECT: str = "insight-live-app"
    GOOGLE_CLOUD_LOCATION: str = "global"
    GOOGLE_GENAI_USE_VERTEXAI: bool = True
    GCP_PROJECT_ID: Optional[str] = None
    GCP_LOCATION: Optional[str] = None
    GEMINI_LOCATION: str = "global"
    GEMINI_MODEL: str = "gemini-3.5-flash"
    GOOGLE_APPLICATION_CREDENTIALS: str = ""

    # Firestore Configuration
    FIRESTORE_DATABASE: str = "(default)"

    @property
    def google_cloud_project(self) -> str:
        return self.GCP_PROJECT_ID or self.GOOGLE_CLOUD_PROJECT or "insight-live-app"

    @property
    def vertex_project(self) -> str:
        return self.google_cloud_project

    @property
    def gemini_location(self) -> str:
        return self.GEMINI_LOCATION or self.GCP_LOCATION or self.GOOGLE_CLOUD_LOCATION or "global"

    @property
    def veo_location(self) -> str:
        return self.VISUAL_GENERATION_LOCATION or self.VEO_LOCATION or "us-central1"

    @property
    def vertex_location(self) -> str:
        # Default for Gemini reasoning services
        return self.gemini_location

    # Google Cloud Speech-to-Text Configuration
    STT_LANGUAGE_CODE: str = "en-US"
    STT_MODEL: str = "latest_long"
    STT_ENABLE_WORD_TIMESTAMPS: bool = True
    STT_SAMPLE_RATE_HERTZ: int = 16000
    STT_ENABLE_AUTOMATIC_PUNCTUATION: bool = True

    # ClickHouse Cloud Configuration
    CLICKHOUSE_HOST: str = "tlr5njnac8.asia-northeast1.gcp.clickhouse.cloud"
    CLICKHOUSE_PORT: int = 8443
    CLICKHOUSE_HTTP_PORT: int = 8443
    CLICKHOUSE_USER: str = "default"
    CLICKHOUSE_PASSWORD: str = ""
    CLICKHOUSE_DATABASE: str = "default"
    CLICKHOUSE_DB: Optional[str] = None
    CLICKHOUSE_SECURE: bool = True

    @property
    def clickhouse_host(self) -> str:
        return self.CLICKHOUSE_HOST

    @property
    def clickhouse_user(self) -> str:
        return self.CLICKHOUSE_USER

    @property
    def clickhouse_password(self) -> str:
        return self.CLICKHOUSE_PASSWORD

    @property
    def clickhouse_database(self) -> str:
        return self.CLICKHOUSE_DATABASE or self.CLICKHOUSE_DB or "default"

    @property
    def clickhouse_secure(self) -> bool:
        return self.CLICKHOUSE_SECURE

    # Media & Storage Configuration
    MEDIA_STORAGE_PROVIDER: str = "gcs"  # Can be "local" or "gcs"
    SAFECUT_MEDIA_BUCKET: str = "safecut-media-prod"
    MEDIA_TEMP_DIR: str = "/tmp/safecut/media"
    MAX_VIDEO_DURATION_SECONDS: int = 7200  # 2 hours max intake limit
    MEDIA_ACCESS_MODE: str = "auto"  # auto, signed_url, proxy
    SAFECUT_SIGNING_SERVICE_ACCOUNT: str = "safecut-media@insight-live-app.iam.gserviceaccount.com"
    MEDIA_SIGNED_URL_TTL_MINUTES: int = 30

    # Visual Generation Provider & Refinement Configuration
    VEO_LOCATION: str = "us-central1"
    VISUAL_GENERATION_LOCATION: Optional[str] = None
    VISUAL_GENERATION_PROVIDER: str = "vertex_ai_veo"
    VISUAL_GENERATION_MODEL: str = "veo-3.1-generate-001"
    VISUAL_GENERATION_FALLBACK_MODELS: List[str] = Field(
        default_factory=lambda: ["veo-3.1-fast-generate-001"]
    )
    ALLOW_SYNTHETIC_VISUAL_FALLBACK: bool = False
    VISUAL_GENERATION_POLL_INTERVAL_SECONDS: int = 5
    VISUAL_GENERATION_TIMEOUT_SECONDS: int = 300
    VISUAL_REFINEMENT_THRESHOLD_MS: int = 5000


settings = Settings()

