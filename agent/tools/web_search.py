"""Поиск в интернете через DuckDuckGo (ddgs)."""

from __future__ import annotations

from typing import Any

from ddgs import DDGS

SCHEMA = {
    "type": "function",
    "function": {
        "name": "web_search",
        "description": (
            "Поиск в интернете через DuckDuckGo. Для актуальных новостей, фактов и данных, "
            "которых нет у модели."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Поисковый запрос"},
                "max_results": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 10,
                    "default": 5,
                },
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
}


def web_search(query: str, max_results: int = 5) -> dict[str, Any]:
    """Поиск DDGS.text, нормализация title/url/snippet."""
    limit = max(1, min(int(max_results), 10))
    try:
        with DDGS() as ddgs:
            raw_results = list(ddgs.text(query, max_results=limit))
    except Exception as exc:  # noqa: BLE001 — контракт error-dict
        return {"error": f"ошибка поиска: {exc}"}
    results: list[dict[str, str]] = []
    for item in raw_results:
        if not isinstance(item, dict):
            continue
        results.append(
            {
                "title": str(item.get("title") or ""),
                "url": str(item.get("href") or item.get("url") or ""),
                "snippet": str(item.get("body") or item.get("snippet") or ""),
            }
        )
    if not results:
        return {"results": [], "note": "ничего не найдено"}
    return {"results": results}
