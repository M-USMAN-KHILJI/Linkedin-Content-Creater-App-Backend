from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    APP_NAME: str = "LinkedIn AI Content Creator API"
    APP_VERSION: str = "0.1.0"
    ENVIRONMENT: str = "development"
    API_V1_PREFIX: str = "/api/v1"
    CORS_ORIGINS: list[str] = []

    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/linkedin_ai"
    REDIS_URL: str = "redis://localhost:6379/0"

    JWT_SECRET_KEY: str = "change-me"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30
    PASSWORD_RESET_OTP_EXPIRE_MINUTES: int = 10
    PASSWORD_RESET_OTP_MAX_ATTEMPTS: int = 5

    OPENAI_API_KEY: str = ""
    OPENAI_TEXT_MODEL: str = "gpt-5-mini"
    OPENAI_IMAGE_MODEL: str = "gpt-image-1"

    GEMINI_API_KEY: str = ""
    GEMINI_TEXT_MODEL: str = "gemini-3.5-flash-lite"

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


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
