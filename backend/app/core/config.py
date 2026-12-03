"""Application configuration loaded from environment variables / the root `.env`.

Secrets are typed as ``SecretStr`` so they are never rendered by ``repr()``,
logging, or error responses by accident.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]
BACKEND_ROOT = REPO_ROOT / "backend"
AGENT_PROMPT_PATH = REPO_ROOT / "agents" / "dental_research_agent.md"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(REPO_ROOT / ".env"),),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Anthropic / Managed Agents -------------------------------------
    anthropic_api_key: SecretStr | None = None
    anthropic_model: str = "claude-opus-5-5"
    anthropic_effort: Literal["low", "medium", "high", "xhigh", "max"] = "high"
    anthropic_agent_id: str | None = None
    anthropic_agent_version: int | None = None
    anthropic_environment_id: str | None = None
    anthropic_workspace_id: str = "default"
    managed_agents_beta_version: str = "managed-agents-2026-04-01"
    session_budget_usd: float = Field(default=10.0, gt=0, le=1000)

    # --- Database ---------------------------------------------------------
    database_url: SecretStr = SecretStr(
        "postgresql+asyncpg://dentalreach:dentalreach@localhost:5432/dentalreach"
    )
    test_database_url: SecretStr | None = None

    # --- Auth -------------------------------------------------------------
    jwt_secret: SecretStr | None = None
    jwt_access_token_expire_minutes: int = Field(default=720, ge=5, le=60 * 24 * 30)
    jwt_algorithm: str = "HS256"
    auth_cookie_name: str = "dentalreach_session"

    # --- App --------------------------------------------------------------
    app_env: Literal["development", "test", "production"] = "development"
    app_host: str = "127.0.0.1"
    app_port: int = 8000
    log_level: str = "INFO"
    frontend_url: str = "http://localhost:3000"
    qualified_score_threshold: int = Field(default=60, ge=0, le=100)

    # --- Outreach sender context (not secrets) --------------------------
    outreach_sender_name: str = ""
    outreach_company_name: str = ""
    outreach_services_summary: str = (
        "AI voice receptionists, website chatbots, appointment automation, "
        "and website/SEO improvements for dental practices."
    )

    # --- Research defaults -----------------------------------------------
    default_country: str = ""
    default_timezone: str = ""

    # --- Runner tuning ----------------------------------------------------
    stream_max_reconnects: int = 5

    @field_validator(
        "anthropic_agent_id",
        "anthropic_environment_id",
        "anthropic_api_key",
        "jwt_secret",
        "test_database_url",
        mode="before",
    )
    @classmethod
    def _blank_to_none(cls, v: object) -> object:
        if isinstance(v, str) and not v.strip():
            return None
        return v

    @field_validator("anthropic_agent_version", mode="before")
    @classmethod
    def _blank_version(cls, v: object) -> object:
        if isinstance(v, str) and not v.strip():
            return None
        return v

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.frontend_url.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def session_budget_cents(self) -> str:
        """Budget in USD minor units as an integer string, as the API requires."""
        return str(max(1, round(self.session_budget_usd * 100)))

    def managed_agents_configured(self) -> bool:
        return bool(
            self.anthropic_api_key and self.anthropic_agent_id and self.anthropic_environment_id
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
