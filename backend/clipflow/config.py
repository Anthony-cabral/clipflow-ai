from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str
    redis_url: str
    s3_bucket: str
    s3_endpoint_url: str | None = None
    s3_public_endpoint_url: str | None = None
    s3_region: str = "us-east-1"
    serve_media_through_api: bool = False
    cookie_secure: bool = True
    cors_origins: str = ""
    max_upload_mb: int = Field(default=64, ge=1, le=100)
    max_source_pixels: int = Field(default=4096 * 2160, ge=720 * 1280, le=4096 * 2160)
    max_source_seconds: int = Field(default=600, ge=60, le=3600)
    max_active_jobs: int = Field(default=3, ge=1)
    max_daily_jobs: int = Field(default=25, ge=1)
    max_resolution: int = Field(default=1080, ge=720, le=1080)
    max_auto_clips: int = Field(default=5, ge=1, le=20)
    whisper_model: str = ""
    stories_enabled: bool = False
    story_timezone: str = "America/Santo_Domingo"
    story_voice: str = "/opt/clipflow-voice/es_ES-davefx-medium.onnx"
    retention_hours: int = Field(default=24, ge=1)
    ffmpeg_threads: int = Field(default=2, ge=1, le=8)

    @property
    def sqlalchemy_url(self):
        for prefix in ("postgres://", "postgresql://"):
            if self.database_url.startswith(prefix):
                return self.database_url.replace(prefix, "postgresql+psycopg://", 1)
        return self.database_url


@lru_cache
def settings():
    return Settings()


class AuthSettings(BaseSettings):
    app_secret: str = Field(min_length=32)
    admin_password: str = Field(min_length=12)


@lru_cache
def auth_settings():
    return AuthSettings()
