import re
from functools import lru_cache

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    APP_NAME: str = "LinkedIn AI Content Creator API"
    APP_VERSION: str = "0.1.0"
    ENVIRONMENT: str = "development"
    API_V1_PREFIX: str = "/api/v1"
    CORS_ORIGINS: list[str] = []
    # Where phones and email links reach this backend. Railway's own address is used by default.
    PUBLIC_URL: str = ""

    # Set by Railway itself.
    RAILWAY_ENVIRONMENT_NAME: str = ""
    RAILWAY_PUBLIC_DOMAIN: str = ""
    RAILWAY_VOLUME_MOUNT_PATH: str = ""

    DATABASE_URL: str = "postgresql+psycopg://postgres:postgres@localhost:5432/linkedin_ai"
    REDIS_URL: str = "redis://localhost:6379/0"

    JWT_SECRET_KEY: str = "change-me"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30

    # Opens the admin panel. Leaving either one empty turns the panel off.
    ADMIN_EMAIL: str = ""
    ADMIN_PASSWORD: str = ""
    ADMIN_TOKEN_EXPIRE_MINUTES: int = 60

    PASSWORD_RESET_OTP_EXPIRE_MINUTES: int = 10
    PASSWORD_RESET_OTP_MAX_ATTEMPTS: int = 5

    OPENAI_API_KEY: str = ""
    OPENAI_TEXT_MODEL: str = "gpt-5-mini"
    OPENAI_IMAGE_MODEL: str = "gpt-image-1"

    GEMINI_API_KEY: str = ""
    GEMINI_TEXT_MODEL: str = "gemini-3.5-flash-lite"
    GEMINI_BACKUP_MODEL: str = "gemini-3.1-flash-lite"  # Used while the main model is overloaded.

    TAVILY_API_KEY: str = ""

    NVIDIA_NIM_API_KEY: str = ""
    NVIDIA_NIM_IMAGE_MODEL: str = "black-forest-labs/flux-3-image-klein"

    HUGGINGFACE_API_KEY: str = ""

    POLLINATIONS_API_KEY: str = ""

    LINKEDIN_CLIENT_ID: str = ""
    LINKEDIN_CLIENT_SECRET: str = ""
    LINKEDIN_REDIRECT_URI: str = ""
    LINKEDIN_SCOPES: str = "openid profile email w_member_social"
    TOKEN_ENCRYPTION_KEY: str = ""

    FIREBASE_PROJECT_ID: str = ""
    FIREBASE_PRIVATE_KEY_ID: str = ""
    FIREBASE_PRIVATE_KEY: str = ""
    FIREBASE_CLIENT_EMAIL: str = ""
    FIREBASE_CLIENT_ID: str = ""

    STORAGE_BACKEND: str = "local"
    MEDIA_ROOT: str = "media"
    S3_BUCKET: str = ""

    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    EMAIL_FROM: str = ""
    # Sends email over HTTPS instead of SMTP, which Railway blocks below its Pro plan.
    BREVO_API_KEY: str = ""

    @field_validator("DATABASE_URL")
    @classmethod
    def use_the_installed_driver(cls, url: str) -> str:
        """Hosts hand out postgres:// or postgresql:// addresses, which name no async driver."""
        return re.sub(r"^postgres(?:ql)?(?:\+\w+)?://", "postgresql+psycopg://", url.strip())

    @model_validator(mode="after")
    def fit_the_host(self) -> "Settings":
        domain = self.RAILWAY_PUBLIC_DOMAIN
        self.PUBLIC_URL = (
            self.PUBLIC_URL or (f"https://{domain}" if domain else "http://127.0.0.1:8000")
        ).rstrip("/")
        if not self.LINKEDIN_REDIRECT_URI:
            self.LINKEDIN_REDIRECT_URI = f"{self.PUBLIC_URL}{self.API_V1_PREFIX}/linkedin/callback"
        if self.RAILWAY_VOLUME_MOUNT_PATH:
            # Files anywhere else are lost at every deploy.
            self.MEDIA_ROOT = self.RAILWAY_VOLUME_MOUNT_PATH
        if self.RAILWAY_ENVIRONMENT_NAME:
            self.ENVIRONMENT = "production"
            self._refuse_unsafe_settings()
        return self

    def _refuse_unsafe_settings(self) -> None:
        problems = []
        if re.search(r"@(localhost|127\.0\.0\.1)\b", self.DATABASE_URL):
            problems.append("DATABASE_URL must be ${{Postgres.DATABASE_URL}}, not your computer")
        if len(self.JWT_SECRET_KEY) < 32 or re.search(r"change|replace", self.JWT_SECRET_KEY, re.I):
            problems.append("JWT_SECRET_KEY must be a new random value of at least 32 characters")
        if not self.TOKEN_ENCRYPTION_KEY:
            problems.append("TOKEN_ENCRYPTION_KEY is missing")
        if re.search(r"//(localhost|127\.0\.0\.1)\b", self.LINKEDIN_REDIRECT_URI):
            problems.append("LINKEDIN_REDIRECT_URI must be removed, it points to your computer")
        if self.ADMIN_PASSWORD and len(self.ADMIN_PASSWORD) < 12:
            problems.append("ADMIN_PASSWORD must have at least 12 characters")
        if problems:
            raise ValueError("Fix these Railway variables: " + "; ".join(problems))


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
