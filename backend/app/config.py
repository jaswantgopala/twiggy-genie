"""Settings. Values in backend/.env replace these defaults."""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///twiggy.db"
    token_days: int = 7


settings = Settings()