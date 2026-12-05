"""Фабрика OpenAI-клиента и retry-обёртка chat completions."""

from __future__ import annotations

import logging
import time
from typing import Any

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AuthenticationError,
    OpenAI,
    RateLimitError,
)

from agent.config import Settings

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 3
RETRY_BACKOFF_SECONDS = (1, 2, 4)


class LLMAuthError(RuntimeError):
    """Неверный ключ или base_url (HTTP 401)."""


class LLMError(RuntimeError):
    """Невосстановимая ошибка запроса к LLM."""


def create_client(settings: Settings) -> OpenAI:
    """OpenAI-совместимый клиент (OpenAI, Polza.ai и др.)."""
    return OpenAI(
        api_key=settings.openai_api_key,
        base_url=settings.openai_base_url,
        timeout=30.0,
        max_retries=0,
    )


def _is_retryable_status(status: int | None) -> bool:
    if status is None:
        return False
    return status == 429 or status >= 500


def chat_with_retry(
    client: Any,
    model: str,
    messages: list[dict[str, Any]],
    *,
    tools: list[dict[str, Any]] | None = None,
    tool_choice: str | dict[str, Any] | None = None,
) -> Any:
    """Запрос chat.completions с 3 попытками и backoff 1/2/4 с на 429/5xx/timeout."""
    kwargs: dict[str, Any] = {"model": model, "messages": messages}
    if tools:
        kwargs["tools"] = tools
    if tool_choice is not None:
        kwargs["tool_choice"] = tool_choice

    last_error: Exception | None = None
    for attempt in range(MAX_ATTEMPTS):
        try:
            return client.chat.completions.create(**kwargs)
        except AuthenticationError as exc:
            raise LLMAuthError(
                "Ошибка авторизации LLM (401). Проверьте OPENAI_API_KEY и OPENAI_BASE_URL."
            ) from exc
        except (RateLimitError, APITimeoutError, APIConnectionError) as exc:
            last_error = exc
            logger.warning("Повтор запроса к LLM (%s/%s): %s", attempt + 1, MAX_ATTEMPTS, exc)
        except APIStatusError as exc:
            status = getattr(exc, "status_code", None)
            if status == 401:
                raise LLMAuthError(
                    "Ошибка авторизации LLM (401). Проверьте OPENAI_API_KEY и OPENAI_BASE_URL."
                ) from exc
            if _is_retryable_status(status):
                last_error = exc
                logger.warning(
                    "Повтор запроса к LLM (%s/%s): HTTP %s",
                    attempt + 1,
                    MAX_ATTEMPTS,
                    status,
                )
            else:
                raise LLMError(f"ошибка LLM: HTTP {status}") from exc
        except TimeoutError as exc:
            last_error = exc
        if attempt < MAX_ATTEMPTS - 1:
            time.sleep(RETRY_BACKOFF_SECONDS[attempt])
            continue
        raise LLMError(f"не удалось получить ответ LLM после {MAX_ATTEMPTS} попыток: {last_error}")
    raise LLMError("не удалось получить ответ LLM")
