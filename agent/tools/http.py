"""Общие HTTP-запросы для инструментов (httpx, timeout, 429)."""

from __future__ import annotations

import logging
import time
from typing import Any

import httpx

logger = logging.getLogger(__name__)

HTTP_TIMEOUT = 10.0
RETRY_PAUSE_SECONDS = 1.0


class ToolHttpError(Exception):
    """Ошибка HTTP, которую хендлер превращает в error-dict."""


def get_json(url: str, *, params: dict[str, Any] | None = None) -> Any:
    """GET JSON с timeout=10 и одним повтором при 429."""
    with httpx.Client(timeout=HTTP_TIMEOUT) as client:
        response: httpx.Response | None = None
        for attempt in range(2):
            try:
                response = client.get(url, params=params)
            except httpx.TimeoutException as exc:
                raise ToolHttpError("таймаут запроса") from exc
            except httpx.RequestError as exc:
                raise ToolHttpError(f"сетевая ошибка: {exc}") from exc
            if response.status_code == 429 and attempt == 0:
                logger.info("HTTP 429, повтор через %s с: %s", RETRY_PAUSE_SECONDS, url)
                time.sleep(RETRY_PAUSE_SECONDS)
                continue
            break
        if response is None:
            raise ToolHttpError("пустой HTTP-ответ")
        if response.status_code == 429:
            raise ToolHttpError("превышен лимит запросов (429)")
        if response.status_code >= 400:
            raise ToolHttpError(f"HTTP {response.status_code}")
        try:
            return response.json()
        except ValueError as exc:
            raise ToolHttpError("ответ не является JSON") from exc
