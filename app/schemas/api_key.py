from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class ApiKeyCreate(BaseModel):
    """Тело запроса для создания нового API-ключа."""

    model_config = ConfigDict(
        json_schema_extra={"example": {"issued_for": "telegram_bot", "owner_email": "user@example.com"}}
    )

    issued_for: str = Field(
        ...,
        min_length=3,
        max_length=100,
        description="Описание клиента или сервиса, для которого выдаётся ключ.",
        examples=["telegram_bot"],
    )
    owner_email: EmailStr = Field(
        ...,
        description="Контактный email владельца ключа.",
        examples=["user@example.com"],
    )
    comment: str | None = Field(
        None,
        max_length=500,
        description="Произвольный комментарий для внутреннего использования.",
        examples=["Ключ для интеграции с системой аналитики."],
    )
    expires_at: datetime | None = Field(
        None,
        description="Дата и время истечения срока действия ключа. Если не указано — ключ бессрочный.",
        examples=["2027-01-01T00:00:00Z"],
    )


class ApiKeyResponse(BaseModel):
    """Ответ при создании API-ключа. Содержит сам ключ — отображается только один раз."""

    model_config = ConfigDict(from_attributes=True)

    api_key: str = Field(
        ...,
        description="Сгенерированный API-ключ. Сохраните его — повторно получить невозможно.",
        examples=["wfe_<секрет>"],
    )
    api_key_prefix: str = Field(..., description="Префикс ключа для идентификации в логах.", examples=["wfe_a1b2c3d4"])
    issued_for: str = Field(..., description="Назначение ключа.", examples=["telegram_bot"])
    owner_email: EmailStr = Field(..., description="Email владельца ключа.", examples=["user@example.com"])
    comment: str | None = Field(None, description="Комментарий.", examples=[None])
    created_at: datetime = Field(..., description="Дата и время создания ключа.", examples=["2026-01-01T00:00:00Z"])
    expires_at: datetime | None = Field(
        None, description="Дата истечения срока действия. None — бессрочный.", examples=[None]
    )
    is_active: bool = Field(..., description="Статус активности ключа.", examples=[True])


class ApiKeyDeactivateRequest(BaseModel):
    """Тело запроса для деактивации API-ключа по его префиксу."""

    model_config = ConfigDict(json_schema_extra={"example": {"api_key_prefix": "wfe_a1b2c3d4"}})

    api_key_prefix: str = Field(
        ...,
        min_length=12,
        max_length=16,
        description="Префикс API-ключа для деактивации.",
        examples=["wfe_a1b2c3d4"],
    )


class ApiKeyStatusResponse(BaseModel):
    """Ответ с актуальным статусом активности API-ключа."""

    model_config = ConfigDict(from_attributes=True)

    api_key_prefix: str = Field(..., description="Префикс API-ключа.", examples=["wfe_a1b2c3d4"])
    is_active: bool = Field(
        ..., description="Текущий статус активности: True — активен, False — деактивирован.", examples=[False]
    )


class ApiKeyInfoResponse(BaseModel):
    """Полная безопасная информация об API-ключе (без хешированного значения)."""

    model_config = ConfigDict(from_attributes=True)

    id: int = Field(..., description="Уникальный идентификатор записи в БД.", examples=[1])
    api_key_prefix: str = Field(..., description="Префикс ключа для идентификации.", examples=["wfe_a1b2c3d4"])
    issued_for: str = Field(..., description="Назначение ключа.", examples=["telegram_bot"])
    owner_email: EmailStr = Field(..., description="Email владельца ключа.", examples=["user@example.com"])
    comment: str | None = Field(None, description="Комментарий.", examples=[None])
    created_at: datetime = Field(..., description="Дата и время создания ключа.", examples=["2026-01-01T00:00:00Z"])
    expires_at: datetime | None = Field(
        None, description="Дата истечения срока действия. None — бессрочный.", examples=[None]
    )
    is_active: bool = Field(..., description="Статус активности ключа.", examples=[True])
