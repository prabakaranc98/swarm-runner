from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ENGINE = Path(__file__).resolve().parents[1]
IN_CHECKOUT = ENGINE.name == "engine" and (ENGINE / "pyproject.toml").is_file()
DATA = ENGINE / "data" if IN_CHECKOUT else Path.cwd() / ".swarm-lab"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(ENGINE.parent / ".env", Path(".env")) if IN_CHECKOUT else Path(".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    anthropic_api_key: str | None = None
    swarm_claude_cli: bool = False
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
    swarm_db_path: str = str(DATA / "runs.sqlite")
    swarm_workspace_path: str = str(DATA / "workspaces")


@lru_cache
def get_settings() -> Settings:
    return Settings()
