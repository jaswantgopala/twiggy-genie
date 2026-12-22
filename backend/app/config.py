"""Settings. Values in backend/.env replace these defaults."""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///twiggy.db"
    token_days: int = 7
    # 10 means a 40-minute delivery takes 4 real minutes, which suits a demo.
    order_speed: float = 10

    # Any provider with an OpenAI-style API works. Models are tried in order.
    groq_api_key: str = ""
    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_models: str = "openai/gpt-oss-120b,openai/gpt-oss-20b,qwen/qwen3.8-27b"


settings = Settings()