"""Курсы фиатных валют через open.er-api.com."""

from __future__ import annotations

from typing import Any

from agent.tools.http import ToolHttpError, get_json

RATES_URL = "https://open.er-api.com/v6/latest/{base}"

SCHEMA = {
    "type": "function",
    "function": {
        "name": "get_fiat_rates",
        "description": "Курсы фиатных валют относительно базовой (open.er-api.com, есть RUB).",
        "parameters": {
            "type": "object",
            "properties": {
                "base": {"type": "string", "default": "USD", "description": "Базовая валюта"},
                "targets": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Список валют, курсы которых нужны",
                },
            },
            "required": [],
            "additionalProperties": False,
        },
    },
}


def get_fiat_rates(base: str = "USD", targets: list[str] | None = None) -> dict[str, Any]:
    """Курсы base → targets. Неизвестные валюты — в unknown, без падения."""
    if targets is None:
        targets = ["EUR", "RUB"]
    base_code = (base or "USD").upper()
    try:
        data = get_json(RATES_URL.format(base=base_code))
    except ToolHttpError as exc:
        return {"error": str(exc)}
    if not isinstance(data, dict):
        return {"error": "некорректный ответ API курсов"}
    if data.get("result") == "error":
        return {"error": data.get("error-type") or f"неизвестная базовая валюта: {base_code}"}
    all_rates = data.get("rates") or {}
    rates: dict[str, float] = {}
    unknown: list[str] = []
    for raw in targets:
        code = str(raw).upper()
        if code in all_rates:
            rates[code] = all_rates[code]
        else:
            unknown.append(code)
    result: dict[str, Any] = {
        "base": data.get("base_code") or base_code,
        "rates": rates,
        "updated_at": data.get("time_last_update_utc") or data.get("time_last_update_unix"),
    }
    if unknown:
        result["unknown"] = unknown
    return result
