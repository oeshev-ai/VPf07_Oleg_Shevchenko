"""Реестр инструментов: схемы OpenAI + обработчики, без декораторов."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from agent.tools import calculator, crypto, fiat, files, qr, weather, web_search

logger = logging.getLogger(__name__)

TOOL_SCHEMAS: list[dict[str, Any]] = [
    web_search.SCHEMA,
    weather.SCHEMA,
    crypto.SCHEMA,
    fiat.SCHEMA,
    files.SCHEMA_READ,
    files.SCHEMA_WRITE,
    files.SCHEMA_LIST,
    qr.SCHEMA,
    calculator.SCHEMA,
]

HANDLERS: dict[str, Callable[..., dict[str, Any]]] = {
    "web_search": web_search.web_search,
    "get_weather": weather.get_weather,
    "get_crypto_price": crypto.get_crypto_price,
    "get_fiat_rates": fiat.get_fiat_rates,
    "read_file": files.read_file,
    "write_file": files.write_file,
    "list_files": files.list_files,
    "generate_qr": qr.generate_qr,
    "calculate": calculator.calculate,
}


def configure(workspace_dir: str | Path) -> None:
    """Задать песочницу для файловых инструментов."""
    files.set_workspace(workspace_dir)


def dispatch(name: str, arguments: str) -> dict[str, Any]:
    """Вызвать инструмент по имени. Никогда не бросает исключение наружу."""
    handler = HANDLERS.get(name)
    if handler is None:
        return {"error": f"неизвестный инструмент: {name}"}
    try:
        parsed = json.loads(arguments) if arguments else {}
    except json.JSONDecodeError as exc:
        return {"error": f"невалидный JSON аргументов: {exc}"}
    if not isinstance(parsed, dict):
        return {"error": "аргументы инструмента должны быть JSON-объектом"}
    try:
        result = handler(**parsed)
    except TypeError as exc:
        logger.warning("Некорректные аргументы %s: %s", name, exc)
        return {"error": f"некорректные аргументы: {exc}"}
    except Exception as exc:  # noqa: BLE001 — контракт: ошибка уходит в dict
        logger.warning("Ошибка инструмента %s: %s", name, exc)
        return {"error": str(exc)}
    if not isinstance(result, dict):
        return {"error": "инструмент вернул не объект"}
    return result
