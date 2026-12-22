"""Settings. Values in backend/.env replace these defaults."""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///twiggy.db"
    token_days: int = 7
    # 10 means a 40-minute delivery takes 4 real minutes, which suits a demo.
    order_speed: float = 10


settings = Settings()