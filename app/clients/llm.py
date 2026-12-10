import asyncio
import json
import logging
import random
from collections.abc import Callable
from functools import partial
from threading import Lock
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from exceptions.llm import (
    LlmApiRequestError,
    LlmClientContentError,
    LlmClientRequestError,
)
from privacy.pii import (
    neutralize_pii_placeholders,
    pii_redaction_scope,
    redact_pii_value,
)

PydanticModel = TypeVar("PydanticModel", bound=BaseModel)
logger = logging.getLogger(__name__)
_redaction_lock = Lock()


class LlmClient:
    """Клиент для работы с OpenAI-совместимыми LLM API."""

    DEFAULT_TIMEOUT_SECONDS = 90
    DEFAULT_RETRIES = 3
    DEFAULT_RETRY_DELAY = 1.0
    DEFAULT_MAX_RETRY_DELAY = 30.0
    DEFAULT_MAX_COMPLETION_TOKENS = 6000
    JITTER_RATIO = 0.1

    def __init__(
        self,
        httpx_client: httpx.AsyncClient,
        model: str,
        url: str,
        headers: dict[str, str],
        stream: bool = False,
        *,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        retries: int = DEFAULT_RETRIES,
        delay: float = DEFAULT_RETRY_DELAY,
        max_delay: float = DEFAULT_MAX_RETRY_DELAY,
        extra_payload: dict[str, Any] | None = None,
        temperature: float | None = None,
        json_mode: bool = True,
    ) -> None:
        if retries < 1:
            raise ValueError("Для запроса к LLM нужна хотя бы одна попытка.")
        self.httpx_client = httpx_client
        self.model = model
        self.url = url
        self.headers = headers
        self.stream = stream
        self.timeout = timeout
        self.delay = delay
        self.max_delay = max_delay
        self.retries = retries
        self.extra_payload = dict(extra_payload or {})
        self.temperature = temperature
        self.json_mode = json_mode

    def _get_backoff_delay(self, attempt: int) -> float:
        """Вычисляет задержку по экспоненциальному алгоритму с джиттером.

        Attempt 1 → ~1s, attempt 2 → ~2s, attempt 3 → ~4s (до max_delay).
        Джиттер до 10% предотвращает одновременные повторы нескольких клиентов.
        """
        delay = min(self.max_delay, self.delay * (2 ** (attempt - 1)))
        return min(self.max_delay, delay + delay * self.JITTER_RATIO * random.random())

    @staticmethod
    def _serialize_redacted_payload(payload: dict[str, Any]) -> str:
        """Обезличивает весь запрос перед отправкой, включая поля провайдера."""
        # Морфологический анализатор переиспользуется между запросами.
        with _redaction_lock, pii_redaction_scope() as redaction_context:
            redaction_context.reserve_aliases(payload)
            safe_payload = redact_pii_value(payload, redaction_context)
        return json.dumps(safe_payload, ensure_ascii=False)

    async def _send_request_to_llm(self, payload: dict[str, Any]) -> Any:
        """Отправляет один запрос к LLM и возвращает декодированный JSON."""
        data_json = await asyncio.to_thread(self._serialize_redacted_payload, payload)
        try:
            logger.info("📤 Отправка запроса к LLM, модель: %s", payload.get('model'))
            async with asyncio.timeout(self.timeout):
                response = await self.httpx_client.post(
                    url=self.url,
                    headers=self.headers,
                    content=data_json,
                    timeout=self.timeout,
                )
            response.raise_for_status()
        except httpx.HTTPStatusError as error:
            raise LlmClientRequestError(
                f"HTTP {error.response.status_code}"
            ) from error
        except (httpx.TimeoutException, TimeoutError) as error:
            logger.debug("⏱️ Таймаут запроса к LLM (%s с).", self.timeout)
            raise LlmClientRequestError("Таймаут запроса к LLM") from error
        except httpx.RequestError as error:
            raise LlmClientRequestError(
                f"Сетевая ошибка: {type(error).__name__}"
            ) from error
        try:
            return response.json()
        except ValueError as error:
            raise LlmClientContentError("LLM вернул невалидный JSON-ответ") from error

    def _extract_content(self, response: Any) -> str:
        """Извлекает и валидирует текстовый контент из ответа LLM."""
        try:
            content = response["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as error:
            raise LlmClientContentError(
                f"Невалидная структура ответа LLM: {type(error).__name__}"
            ) from error

        if content is None or (isinstance(content, str) and not content.strip()):
            raise LlmClientContentError("LLM вернул пустой ответ")
        if not isinstance(content, str):
            raise LlmClientContentError("Контент ответа LLM должен быть строкой")

        safe_content, placeholder_counts = neutralize_pii_placeholders(content)
        if placeholder_counts:
            logger.warning(
                "LLM вернул служебные PII-маркеры; они нейтрализованы. Типы: %s.",
                ", ".join(sorted(placeholder_counts)),
            )
        return safe_content

    def _extract_validated(self, response: Any, schema: type[PydanticModel]) -> PydanticModel:
        """Извлекает контент из ответа LLM и валидирует его по Pydantic-схеме."""
        content = self._extract_content(response)
        try:
            return schema.model_validate_json(content)
        except ValidationError as error:
            raise LlmClientContentError(
                f"Ответ не соответствует схеме {schema.__name__}"
            ) from error

    async def _fetch_with_retries(
        self, payload: dict[str, Any], extractor: Callable[[Any], Any]
    ) -> Any:
        """Повторяет ожидаемые ошибки запроса и содержимого с backoff."""
        last_error: Exception | None = None

        for attempt in range(1, self.retries + 1):
            try:
                response = await self._send_request_to_llm(payload)
                content = extractor(response)
                if attempt > 1:
                    logger.info("✅ Ответ от LLM получен с %s-й попытки", attempt)
                return content
            except LlmClientContentError as error:
                last_error = error
                logger.warning(
                    "📭 Некорректный контент от LLM (попытка %d/%d): %s",
                    attempt, self.retries, error
                )
            except LlmClientRequestError as error:
                last_error = error
                logger.warning(
                    "⚠️ Ошибка запроса к LLM (попытка %d/%d): %s",
                    attempt, self.retries, error
                )

            if attempt < self.retries:
                delay = self._get_backoff_delay(attempt)
                logger.info(
                    "🔄 Повтор через %.1fс (следующая попытка: %d/%d)",
                    delay, attempt + 1, self.retries
                )
                await asyncio.sleep(delay)

        logger.error(
            "❌ Не удалось получить ответ от LLM после %d попыток. Последняя ошибка: %s",
            self.retries, last_error
        )
        raise LlmApiRequestError(
            error_details=str(last_error),
            request_url=self.url,
        )

    async def get_llm_response(
        self,
        content: str,
        prompt: str,
        model: str | None = None,
        schema: type[PydanticModel] | None = None,
        max_completion_tokens: int = DEFAULT_MAX_COMPLETION_TOKENS,
    ) -> str | PydanticModel:
        """Получает ответ от LLM.

        Args:
            content: Пользовательское сообщение.
            prompt: Системный промпт.
            model: Модель для этого запроса, если отличается от настроенной.
            schema: Pydantic-схема ответа. Для поддерживающих провайдеров включает JSON-режим.
            max_completion_tokens: Лимит токенов ответа.

        Returns:
            Текст или экземпляр переданной схемы.

        Raises:
            LlmApiRequestError: Если корректный ответ не получен за заданное число попыток.
        """
        payload: dict[str, Any] = {
            "model": model or self.model,
            "messages": [
                {"role": "system", "content": prompt},
                {"role": "user", "content": content},
            ],
            "max_completion_tokens": max_completion_tokens,
            "stream": self.stream,
        }
        if self.temperature is not None:
            payload["temperature"] = self.temperature
        if schema is not None and self.json_mode:
            payload["response_format"] = {"type": "json_object"}
        payload.update(self.extra_payload)
        extractor = (
            partial(self._extract_validated, schema=schema)
            if schema is not None else self._extract_content
        )
        return await self._fetch_with_retries(payload, extractor=extractor)
