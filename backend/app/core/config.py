"""Application configuration loaded from environment variables (pydantic v2).

All secrets live in the environment only (never hardcoded). A .env file is
supported via python-dotenv for local development. Settings is instantiable so
it can be used in tests with overrides.
"""
from __future__ import annotations

import os
from functools import lru_cache

from dotenv import load_dotenv
from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict

load_dotenv()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- Core ---
    APP_NAME: str = "AI Agent Platform"
    ENVIRONMENT: str = "development"
    DEBUG: bool = False
    BASE_URL: str = "http://localhost:8000"
    FRONTEND_URL: str = "http://localhost:3000"

    # --- Security ---
    SECRET_KEY: str = "change-me-in-production-please"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30

    # --- Database ---
    DATABASE_URL: str = "postgresql+psycopg://postgres:postgres@localhost:5432/aiagent"

    DB_POOL_SIZE: int = 5
    DB_MAX_OVERFLOW: int = 10

    # --- Redis / Queue ---
    REDIS_URL: str = "redis://localhost:6379/0"
    CELERY_BROKER_URL: str = "redis://localhost:6379/0"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/0"

    # --- Background work ---
    SCHEDULER_ENABLED: bool = True  # run due automations from this process
    MAX_INLINE_JOBS: int = 5  # jobs run at once inside the API when no Celery worker is alive
    TASK_TIMEOUT_SECONDS: int = 600
    MAX_AUTOMATIONS_PER_USER: int = 20
    MIN_AUTOMATION_INTERVAL_MINUTES: int = 15

    # --- Agents ---
    MAX_TOOL_STEPS: int = 5
    # External MCP/Composio tools use ONE shared account for every user of this server, so they
    # stay off unless you run Abrazy only for yourself.
    MCP_SHARED_TOOLS_ENABLED: bool = False

    # --- Rate limiting ---
    RATE_LIMIT_PER_MINUTE: int = 60
    LOGIN_ATTEMPTS_PER_MINUTE: int = 10  # per email + IP
    # Trust X-Forwarded-For from the hosting proxy (Render, Fly, Vercel). Only enable behind a proxy.
    TRUST_PROXY_HEADERS: bool = False
    CLIENT_IP_HEADER: str | None = None  # e.g. "CF-Connecting-IP" on Render/Cloudflare

    # --- Email (magic links) ---
    RESEND_API_KEY: str | None = None
    EMAIL_FROM: str = "Abrazy AI <login@abrazy.ai>"
    # Development only: return the magic link in the API response instead of emailing it.
    # Ignored unless ENVIRONMENT is "development" or "test".
    MAGIC_LINK_DEBUG: bool = False

    # --- LLM providers (Ollama is default / local, no key required) ---
    LLM_PROVIDER: str = "ollama"  # ollama | openai | anthropic | groq | gemini
    OLLAMA_BASE_URL: str = "http://127.0.0.1:11434"
    OLLAMA_MODEL: str = "gemma3:4b"
    OPENAI_API_KEY: str | None = None
    OPENAI_MODEL: str = "gpt-4o-mini"
    ANTHROPIC_API_KEY: str | None = None
    ANTHROPIC_MODEL: str = "claude-haiku-5-5"
    GROQ_API_KEY: str | None = None
    GROQ_MODEL: str = "openai/gpt-oss-120b"
    GEMINI_API_KEY: str | None = None
    GEMINI_MODEL: str = "gemini-3.8-flash"

    # --- Integrations (OAuth secrets, env only) ---
    GMAIL_CLIENT_ID: str | None = None
    GMAIL_CLIENT_SECRET: str | None = None
    SLACK_CLIENT_ID: str | None = None
    SLACK_CLIENT_SECRET: str | None = None
    NOTION_CLIENT_ID: str | None = None
    NOTION_CLIENT_SECRET: str | None = None
    GITHUB_CLIENT_ID: str | None = None
    GITHUB_CLIENT_SECRET: str | None = None
    
    # --- OAuth Authentication Providers ---
    GOOGLE_CLIENT_ID: str | None = None
    GOOGLE_CLIENT_SECRET: str | None = None
    MICROSOFT_CLIENT_ID: str | None = None
    MICROSOFT_CLIENT_SECRET: str | None = None
    BACKEND_URL: str = "http://localhost:8000"

    # --- Billing ---
    STRIPE_SECRET_KEY: str | None = None
    STRIPE_WEBHOOK_SECRET: str | None = None
    BILLING_ENABLED: bool = False

    # --- CORS ---
    CORS_ORIGINS: list[str] | str = ["http://localhost:3000"]

    # --- Misc ---
    LOG_LEVEL: str = "INFO"

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            APP_NAME=os.getenv("APP_NAME", "AI Agent Platform"),
            ENVIRONMENT=os.getenv("ENVIRONMENT", "development"),
            DEBUG=os.getenv("DEBUG", "false").lower() in {"1", "true", "yes", "on"},
            SECRET_KEY=os.getenv("SECRET_KEY", "change-me-in-production-please"),
            LLM_PROVIDER=os.getenv("LLM_PROVIDER", "ollama"),
            CORS_ORIGINS=[o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",") if o.strip()],
        )


_DEFAULT_SECRET = "change-me-in-production-please"
_LOCAL_ENVIRONMENTS = {"development", "test", "local"}


def is_local_env(s: "Settings") -> bool:
    return s.ENVIRONMENT.lower() in _LOCAL_ENVIRONMENTS


def check_security_settings(s: "Settings") -> list[str]:
    """Return problems that make the config unsafe outside local development."""
    problems = []
    if s.SECRET_KEY == _DEFAULT_SECRET or len(s.SECRET_KEY) < 32:
        problems.append("SECRET_KEY must be set to a random value of at least 32 characters")
    if s.MAGIC_LINK_DEBUG:
        problems.append("MAGIC_LINK_DEBUG must be false")
    return problems


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
