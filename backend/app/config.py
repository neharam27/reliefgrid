"""Application settings, read from the environment and an optional .env file."""

from functools import lru_cache
from pathlib import Path
from typing import Literal, Self

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_PLACEHOLDER_MARKER = "change-me"
_MIN_SECRET_LENGTH = 32
# Anchored to this file, so the working directory never decides which .env is read.
_BACKEND_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(_BACKEND_DIR.parent / ".env", _BACKEND_DIR / ".env"), extra="ignore"
    )

    environment: Literal["local", "test", "dev", "prod"] = "local"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    demo_mode: bool = False
    demo_password: SecretStr = SecretStr("demo-password")

    database_url: str = "postgresql+asyncpg://reliefgrid:reliefgrid@localhost:5433/reliefgrid"
    redis_url: str = "redis://localhost:6380/0"
    db_pool_size: int = 10
    db_max_overflow: int = 20

    # None means real AWS SQS.
    queue_endpoint_url: str | None = "http://localhost:9324"
    queue_name: str = "intake"
    dlq_name: str = "intake-dlq"
    aws_region: str = "us-east-1"
    aws_access_key_id: str | None = None
    aws_secret_access_key: SecretStr | None = None

    jwt_secret: SecretStr = SecretStr("local-dev-jwt-secret-change-me-0000000000")
    access_token_ttl_minutes: int = 15
    refresh_token_ttl_days: int = 7
    bcrypt_rounds: int = 12
    cookie_secure: bool = False
    webhook_secret: SecretStr = SecretStr("local-dev-webhook-secret-change-me")

    # Header that holds the visitor's own address, for deployments behind CloudFront. See
    # app/ratelimit.py before setting it.
    client_address_header: str | None = None
    rate_limit_form_per_minute: int = 10  # per client address
    rate_limit_webhook_per_minute: int = 120  # per sender
    rate_limit_login_per_minute: int = 10  # per account, from one client address
    rate_limit_login_per_address_per_minute: int = 30  # across all accounts

    worker_concurrency: int = 10
    worker_metrics_port: int = 9100
    # Wait before a failed message is retried. Doubles each attempt, capped at a minute.
    worker_retry_delay_seconds: int = 5
    max_attempts: int = 5
    sweeper_interval_seconds: int = 60
    sweeper_pending_age_seconds: int = 120
    sweeper_processing_timeout_seconds: int = 300

    llm_provider: Literal["fake", "anthropic", "openai"] = "fake"
    llm_model: str = "claude-haiku-5-5"
    anthropic_api_key: SecretStr | None = None
    openai_api_key: SecretStr | None = None
    # Any server that speaks the OpenAI chat API works, for example Ollama on this machine
    # (http://127.0.0.1:11434/v1). A local model on a CPU is slow, so the wait is a setting too.
    openai_base_url: str = "https://api.openai.com/v1"
    llm_timeout_seconds: float = 20.0

    embedder: Literal["fake", "fastembed", "openai"] = "fake"
    geocoder: Literal["gazetteer", "nominatim"] = "gazetteer"
    nominatim_url: str = "https://nominatim.openstreetmap.org"
    dedup_similarity: float = 0.85
    # Stricter, for when either report only names a neighbourhood. See ai/dedup.py.
    dedup_area_similarity: float = 0.90
    dedup_radius_m: int = 500
    dedup_window_hours: int = 6
    # Volunteers' photos: in this S3 bucket if one is named, else in a folder (relative paths
    # are from the working directory). Several API tasks share no disk, so the cloud needs a bucket.
    upload_bucket: str | None = None
    s3_endpoint_url: str | None = None  # None means real AWS S3
    upload_dir: str = "uploads"
    rate_limit_upload_per_minute: int = 30  # per volunteer

    @model_validator(mode="after")
    def _refuse_placeholder_secrets_when_deployed(self) -> Self:
        if self.environment in ("local", "test"):
            return self
        for name in ("jwt_secret", "webhook_secret"):
            value: str = getattr(self, name).get_secret_value()
            if _PLACEHOLDER_MARKER in value or len(value) < _MIN_SECRET_LENGTH:
                raise ValueError(f"{name.upper()} must be a real secret outside local/test")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
