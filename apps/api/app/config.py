from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    DATABASE_URL: str = ""
    JWT_SECRET: str = "change-me-in-production"
    JWT_EXPIRES_IN: str = "30d"
    PORT: int = 8000
    APP_URL: str = ""
    VAPID_PUBLIC_KEY: str = ""
    VAPID_PRIVATE_KEY: str = ""
    VAPID_EMAIL: str = "mailto:admin@tournax.app"
    GEMINI_API_KEY: str = ""
    S3_BUCKET: str = ""
    S3_ACCESS_KEY: str = ""
    S3_SECRET_KEY: str = ""
    S3_ENDPOINT: str = "http://127.0.0.1:1106"
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    GMAIL_USER: str = ""
    GMAIL_APP_PASSWORD: str = ""
    REDIS_URL: str = "redis://localhost:6379"
    ADMIN_UPI_ID: str = ""
    SESSION_SECRET: str = "change-me"

    class Config:
        env_file = ".env"
        extra = "ignore"


@lru_cache()
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
