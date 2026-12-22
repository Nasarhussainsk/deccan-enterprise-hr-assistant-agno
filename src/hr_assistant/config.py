from functools import lru_cache
from pathlib import Path
from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]

class Settings(BaseSettings):
    openai_api_key: str = Field(default="", repr=False)
    openai_chat_model: str = "gpt-4o-mini"
    openai_embedding_model: str = "text-embedding-3-small"
    database_path: str = "data/database/deccan_hr.sqlite"
    handbook_path: str = "data/source/handbook.pdf"
    chroma_path: str = "data/vectorstore/chroma"
    app_env: str = "development"
    demo_auth_enabled: bool = True
    oidc_issuer: str = ""
    oidc_audience: str = ""
    oidc_jwks_url: str = ""
    agno_tracing_enabled: bool = False
    agno_trace_db_path: str = "data/observability/agno_traces.sqlite"
    api_url: str = "http://127.0.0.1:8000"
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @model_validator(mode="after")
    def secure_mode(self):
        if self.app_env == "production" and self.demo_auth_enabled:
            raise ValueError("Demo authentication is forbidden in production")
        return self

    def path(self, value: str) -> Path:
        p = Path(value)
        return p if p.is_absolute() else (ROOT / p).resolve()

@lru_cache
def settings() -> Settings:
    return Settings()
