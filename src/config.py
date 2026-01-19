"""
Конфигурация приложения через Pydantic Settings.
Загружает переменные окружения из .env файла.
"""

import re
from functools import lru_cache
from typing import Optional

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Настройки приложения."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # === ОБЯЗАТЕЛЬНЫЕ ===
    bot_token: str = Field(..., description="Telegram Bot Token")
    database_url: str = Field(..., description="URL подключения к БД")
    owner_tg_id: int = Field(..., description="Telegram ID владельца")
    timezone: str = Field(default="Europe/Moscow", description="Часовой пояс")
    agreement_link_regex: str = Field(
        default=r"https?://(?:docs\.google\.com|figma\.com|miro\.com|notion\.so)[^\s]+",
        description="Регулярка для ссылок согласования",
    )

    # === ОПЦИОНАЛЬНЫЕ ===
    openai_api_key: Optional[str] = Field(default=None, description="OpenAI API Key")
    openai_base_url: Optional[str] = Field(
        default=None, 
        description="OpenAI Base URL (для ProxyAPI: https://api.proxyapi.ru/openai/v1)"
    )
    openai_model: str = Field(default="gpt-4o-mini", description="Модель OpenAI")
    agreement_confirm_regex: str = Field(
        default=r"(?i)\bсогласовано\b",
        description="Регулярка для подтверждения согласования",
    )
    close_confirm_regex: str = Field(
        default=r"(?i)\bзакрыто\b",
        description="Регулярка для подтверждения закрытия проекта",
    )
    sla_reply_threshold_seconds: int = Field(
        default=3600, description="Порог SLA в секундах"
    )
    inactivity_days_threshold: int = Field(
        default=5, description="Порог неактивности в днях"
    )
    sla_check_interval_minutes: int = Field(
        default=5, description="Интервал проверки SLA в минутах"
    )

    @field_validator("agreement_link_regex", "agreement_confirm_regex", "close_confirm_regex")
    @classmethod
    def validate_regex(cls, v: str) -> str:
        """Проверяем валидность регулярных выражений."""
        try:
            re.compile(v)
        except re.error as e:
            raise ValueError(f"Невалидное регулярное выражение: {e}")
        return v

    @property
    def agreement_link_pattern(self) -> re.Pattern:
        """Скомпилированный паттерн для ссылок согласования."""
        return re.compile(self.agreement_link_regex)

    @property
    def agreement_confirm_pattern(self) -> re.Pattern:
        """Скомпилированный паттерн для подтверждения согласования."""
        return re.compile(self.agreement_confirm_regex)

    @property
    def close_confirm_pattern(self) -> re.Pattern:
        """Скомпилированный паттерн для подтверждения закрытия проекта."""
        return re.compile(self.close_confirm_regex)

    @property
    def is_openai_enabled(self) -> bool:
        """Проверяем, включена ли интеграция OpenAI."""
        return bool(self.openai_api_key)


@lru_cache
def get_settings() -> Settings:
    """Получение синглтона настроек."""
    return Settings()


