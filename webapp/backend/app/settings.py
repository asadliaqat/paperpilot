"""Environment-backed settings for the PaperPilot API."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    mongodb_uri: str | None = None
    mongodb_database: str = "paperpilot"
    frontend_origin: str = "http://localhost:5173"
    session_cookie_name: str = "paperpilot_session"
    session_ttl_days: int = 14
    session_cookie_secure: bool = False
    artifact_dir: Path = BACKEND_DIR / "private_artifacts"
    worker_poll_seconds: float = 2.0
    web_state_dir: Path = BACKEND_DIR.parent.parent / "agent_state" / "web_jobs"

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
