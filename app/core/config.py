from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed application settings, analogous to Spring configuration properties."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Resilient AI Client"
    app_env: str = "development"
    hf_base_url: str = "https://huggingface.co"

    connect_timeout: float = Field(default=5, gt=0)
    read_timeout: float = Field(default=15, gt=0)
    write_timeout: float = Field(default=10, gt=0)
    pool_timeout: float = Field(default=5, gt=0)
    total_timeout: float = Field(default=60, gt=0)

    max_connections: int = Field(default=10, gt=0)
    max_keepalive_connections: int = Field(default=5, gt=0)
    max_concurrency: int = Field(default=3, gt=0)

    max_attempts: int = Field(default=3, gt=0)
    backoff_base: float = Field(default=1, gt=0)
    backoff_max: float = Field(default=10, gt=0)
    log_level: str = "INFO"

    @model_validator(mode="after")
    def validate_cross_field_rules(self) -> "Settings":
        if self.max_keepalive_connections > self.max_connections:
            raise ValueError("MAX_KEEPALIVE_CONNECTIONS cannot exceed MAX_CONNECTIONS")
        if self.backoff_max < self.backoff_base:
            raise ValueError("BACKOFF_MAX must be at least BACKOFF_BASE")
        if self.log_level.upper() not in {"CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"}:
            raise ValueError("LOG_LEVEL must be CRITICAL, ERROR, WARNING, INFO, or DEBUG")
        self.log_level = self.log_level.upper()
        return self
