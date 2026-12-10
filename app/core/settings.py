import os
from functools import lru_cache
from ipaddress import IPv4Address
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL

BASE_DIR = Path(__file__).resolve().parent.parent.parent


class SettingsBase(BaseSettings):
    """Базовый класс для настроек приложения."""
    model_config = SettingsConfigDict(
        env_file=os.path.join(BASE_DIR, '.env'),
        extra='ignore'
    )


class AppSettings(SettingsBase):
    """Класс настроек для приложения"""
    access_token_hh: SecretStr
    master_api_key: SecretStr
    secret_key: SecretStr
    admin_login: str
    admin_password: SecretStr
    logging_config_path: Path = BASE_DIR / "logging.ini"
    http_timeout: float = Field(90, gt=0)
    http_max_connections: int = Field(100, ge=1)
    http_max_keepalive_connections: int = Field(20, ge=0)
    hh_max_concurrent_requests: int = Field(3, ge=1)
    hh_max_retries: int = Field(3, ge=1)
    hh_retry_delay: float = Field(1.5, ge=0)
    hh_connect_timeout: float = Field(5, gt=0)
    hh_fallback_ip: IPv4Address | None = None
    tv_max_retries: int = Field(3, ge=1)
    tv_retry_delay: float = Field(1.5, ge=0)

    @field_validator("hh_fallback_ip", mode="before")
    @classmethod
    def empty_hh_fallback_ip(cls, value: object) -> object:
        return None if value == "" else value


class DBSettings(SettingsBase):
    """Класс настроек для работы с БД"""
    postgres_host: str
    postgres_port: int | None = Field(None, ge=1, le=65535)
    postgres_user: str
    postgres_password: SecretStr
    postgres_name: str
    postgres_pool_size: int = Field(5, ge=1)
    postgres_max_overflow: int = Field(10, ge=0)
    postgres_pool_timeout: float = Field(30, gt=0)
    postgres_pool_recycle: int = Field(1800, ge=1)

    @property
    def url_connect(self) -> URL:
        # Поддерживаем порт в POSTGRES_HOST и параметры DSN в POSTGRES_NAME.
        address = urlsplit(f"//{self.postgres_host}")
        database, _, query = self.postgres_name.partition("?")
        return URL.create(
            "postgresql+asyncpg",
            username=unquote(self.postgres_user),
            password=unquote(self.postgres_password.get_secret_value()),
            host=address.hostname,
            port=self.postgres_port if self.postgres_port is not None else address.port,
            database=unquote(database),
            query=parse_qs(query),
        )


class LlmSettings(SettingsBase):
    """Настройки OpenAI-совместимого LLM API."""
    llm_api_key: SecretStr
    llm_api_url: SecretStr
    llm_model: str
    llm_timeout: float = Field(90, gt=0)
    llm_retries: int = Field(3, ge=1)
    llm_retry_delay: float = Field(1.0, ge=0)
    llm_max_retry_delay: float = Field(30.0, ge=0)
    llm_json_mode: bool = False


class Settings(BaseSettings):
    """Общий класс работы с чувствительными данными."""
    db: DBSettings = Field(default_factory=DBSettings)
    app: AppSettings = Field(default_factory=AppSettings)
    llm: LlmSettings = Field(default_factory=LlmSettings)


@lru_cache
def get_settings() -> Settings:
    return Settings()
