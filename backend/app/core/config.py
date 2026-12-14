"""Environment-based configuration. Secrets come from .env, never from source."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="TP_", env_file=PROJECT_ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    database_url: str = Field(description="SQLAlchemy URL using the postgresql+psycopg driver")
    cors_origins: str = (
        "http://localhost:8501,http://127.0.0.1:8501,http://localhost:3000,http://127.0.0.1:3000"
    )
    allowed_hosts: str = "localhost,127.0.0.1"

    log_level: str = "INFO"
    log_format: str = Field("text", pattern="^(text|json)$")

    datasets_root: Path = PROJECT_ROOT / "datasets"
    storage_root: Path = PROJECT_ROOT / "storage"

    max_upload_mb: int = Field(512, ge=1)
    max_upload_rows: int = Field(10_000_000, ge=1)
    max_upload_columns: int = Field(512, ge=1)
    max_uncompressed_mb: int = Field(16_384, ge=1, description="Declared Parquet size limit")

    jobs_enabled: bool = True
    job_workers: int = Field(1, ge=1, le=4)
    job_poll_seconds: float = Field(1.0, gt=0)
    job_timeout_seconds: int = Field(3600, ge=1)
    job_max_memory_mb: int = Field(4096, ge=256)
    job_max_attempts: int = Field(2, ge=1)

    # Machine learning. Rows beyond the limit stay in the run's Parquet output.
    stored_predictions_per_run: int = Field(5_000, ge=0, le=100_000)
    max_queued_training_jobs: int = Field(20, ge=1)
    training_threads: int = Field(6, ge=1, le=64)

    # Packet captures and live monitoring
    max_capture_mb: int = Field(256, ge=1)
    max_capture_packets: int = Field(5_000_000, ge=1)
    max_capture_flows: int = Field(200_000, ge=1)
    live_queue_packets: int = Field(20_000, ge=100)
    live_max_flows: int = Field(20_000, ge=100)

    @property
    def cors_origin_list(self) -> list[str]:
        return [v.strip().rstrip("/") for v in self.cors_origins.split(",") if v.strip()]

    @property
    def allowed_host_list(self) -> list[str]:
        return [v.strip() for v in self.allowed_hosts.split(",") if v.strip()]

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
