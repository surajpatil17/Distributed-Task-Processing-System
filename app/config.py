from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # PostgreSQL (Authoritative storage for users, tasks, status, logs, results, schedules)
    postgres_user: str = "taskuser"
    postgres_password: str = "taskpass"
    postgres_db: str = "taskdb"
    postgres_host: str = "postgres"
    postgres_port: int = 5432
    database_url: str = "postgresql://taskuser:taskpass@postgres:5432/taskdb"

    # Redis (Message broker & queue coordination)
    redis_url: str = "redis://redis:6379/0"
    celery_broker_url: str = "redis://redis:6379/0"
    celery_result_backend: str = "redis://redis:6379/1"

    # FastAPI
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    debug: bool = True

    # Monitoring
    flower_port: int = 5555

    # Authentication & Security
    jwt_secret_key: str = "dev-secret-key-change-in-production"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 1440  # 24 hours
    require_auth: bool = False

    # File Storage
    storage_dir: str = "./storage"

    # Optional SMTP (used by email tasks when configured; otherwise simulated)
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "noreply@taskflow.local"

    # App
    app_name: str = "Distributed Task Processing System"
    api_version: str = "v1"

    model_config = SettingsConfigDict(
        env_file=".env",
        case_sensitive=False,
        extra="ignore",
    )


@lru_cache()
def get_settings() -> Settings:
    return Settings()
