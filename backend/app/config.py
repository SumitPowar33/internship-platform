from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "InternForge"
    env: str = "dev"  # dev | test | staging | production
    database_url: str = "postgresql+psycopg://intern:intern_dev_pw@localhost:5432/internship"
    jwt_secret: str = "dev-only-change-me"
    jwt_expire_minutes: int = 60
    cors_origins: str = "http://localhost:5173"
    public_base_url: str = "http://localhost:5173"

    # AI
    ai_provider: str = "mock"  # mock | ollama | anthropic | openai
    ai_model: str = ""
    embedding_provider: str = "mock"  # mock | ollama | openai
    embedding_model: str = ""
    embedding_dim: int = 384
    ollama_url: str = "http://localhost:11434"
    anthropic_api_key: str = ""
    openai_api_key: str = ""
    ai_daily_limit: int = 30
    ai_max_input_chars: int = 2000

    # Certificate evidence signing: base64 of a 32-byte Ed25519 seed. Required outside dev/test.
    evidence_signing_key: str = ""

    # Web Push (free): leave empty to turn phone notifications off. Generate with
    # `python -m app.services.push` and keep the private key secret.
    vapid_public_key: str = ""
    vapid_private_key: str = ""
    vapid_subject: str = "mailto:support@internforge.in"

    # Payments (later)
    payment_provider: str = "manual"  # manual | razorpay

    @model_validator(mode="after")
    def _check_secrets(self):
        if self.env in ("staging", "production") and (
            self.jwt_secret == "dev-only-change-me" or len(self.jwt_secret) < 32
        ):
            raise ValueError("JWT_SECRET must be set to a random value of 32+ chars outside dev")
        if self.env in ("staging", "production") and not self.evidence_signing_key:
            raise ValueError("EVIDENCE_SIGNING_KEY must be set outside dev (see .env.example)")
        return self

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
