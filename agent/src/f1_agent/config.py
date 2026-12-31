"""Application settings read from environment variables and .env."""

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # env_ignore_empty: a blank "GEMINI_API_KEY=" line means "no key".
    model_config = SettingsConfigDict(env_file=".env", env_ignore_empty=True, extra="ignore")

    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    # Empty by default: the api container never receives ADMIN_DSN.
    admin_dsn: str = ""
    reader_dsn: str = ""
    # Used only by bootstrap, which gives this password to the f1_reader role.
    reader_password: SecretStr | None = None


def get_settings() -> Settings:
    return Settings()
