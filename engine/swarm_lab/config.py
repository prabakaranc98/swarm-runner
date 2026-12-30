from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", Path(".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    openai_api_key: str | None = None
    firecrawl_api_key: str | None = None
    mistral_api_key: str | None = None
    openai_model: str = "gpt-6-luna"
    openai_luna_responses_account_verified: bool = False
    mistral_model: str = "mistral-small-latest"
    openai_mentor_model: str | None = None
    mistral_mentor_model: str | None = None
    engine_host: str = "127.0.0.1"
    engine_port: int = 8765
    lab_ui_origin: str = "http://127.0.0.1:4317"
    swarm_db_path: str = str(REPO_ROOT / "engine" / "data" / "runs.sqlite")
    swarm_workspace_path: str = str(REPO_ROOT / "engine" / "data" / "workspaces")


@lru_cache
def get_settings() -> Settings:
    return Settings()
