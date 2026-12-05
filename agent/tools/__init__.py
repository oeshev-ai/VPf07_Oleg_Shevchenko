"""Реестр инструментов. Заполняется по мере добавления модулей."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

TOOL_SCHEMAS: list[dict[str, Any]] = []
HANDLERS: dict[str, Callable[..., dict[str, Any]]] = {}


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
        return {"error": f"некорректные аргументы: {exc}"}
    except Exception as exc:  # noqa: BLE001 — контракт: ошибка уходит в dict
        return {"error": str(exc)}
    if not isinstance(result, dict):
        return {"error": "инструмент вернул не объект"}
    return result
