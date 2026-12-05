"""Курсы криптовалют через CoinGecko."""

from __future__ import annotations

from typing import Any

from agent.tools.http import ToolHttpError, get_json

PRICE_URL = "https://api.coingecko.com/api/v3/simple/price"
SEARCH_URL = "https://api.coingecko.com/api/v3/search"

SYMBOL_TO_ID: dict[str, str] = {
    "btc": "bitcoin",
    "eth": "ethereum",
    "sol": "solana",
    "ton": "the-open-network",
    "xrp": "ripple",
    "doge": "dogecoin",
    "ada": "cardano",
    "bnb": "binancecoin",
    "avax": "avalanche-2",
    "dot": "polkadot",
    "matic": "matic-network",
    "ltc": "litecoin",
}

SCHEMA = {
    "type": "function",
    "function": {
        "name": "get_crypto_price",
        "description": "Курс криптовалют и изменение за 24 часа (CoinGecko).",
        "parameters": {
            "type": "object",
            "properties": {
                "coins": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Список символов или id (btc, eth, bitcoin, ...)",
                },
                "vs_currency": {
                    "type": "string",
                    "default": "usd",
                    "description": "Котируемая валюта",
                },
            },
            "required": ["coins"],
            "additionalProperties": False,
        },
    },
}


def _resolve_coin_id(coin: str) -> tuple[str | None, str | None]:
    raw = coin.strip()
    if not raw:
        return None, "пустой идентификатор монеты"
    key = raw.lower()
    if key in SYMBOL_TO_ID:
        return SYMBOL_TO_ID[key], None
    if key in SYMBOL_TO_ID.values():
        return key, None
    try:
        data = get_json(SEARCH_URL, params={"query": raw})
    except ToolHttpError as exc:
        return None, str(exc)
    coins = data.get("coins") if isinstance(data, dict) else None
    if not coins:
        return None, f"монета не найдена: {coin}"
    coin_id = coins[0].get("id")
    if not coin_id:
        return None, f"монета не найдена: {coin}"
    return str(coin_id), None


def get_crypto_price(coins: list[str], vs_currency: str = "usd") -> dict[str, Any]:
    """Цены и 24h change. Неизвестные монеты — error по конкретной, остальные ок."""
    if not coins:
        return {"error": "список coins пуст"}
    vs = (vs_currency or "usd").lower()
    ids: list[str] = []
    resolved: list[tuple[str, str]] = []
    errors: dict[str, str] = {}
    for coin in coins:
        original = str(coin)
        coin_id, err = _resolve_coin_id(original)
        if err or not coin_id:
            errors[original] = err or "монета не найдена"
            continue
        resolved.append((original, coin_id))
        if coin_id not in ids:
            ids.append(coin_id)
    prices: dict[str, Any] = {}
    if ids:
        try:
            data = get_json(
                PRICE_URL,
                params={
                    "ids": ",".join(ids),
                    "vs_currencies": vs,
                    "include_24hr_change": "true",
                },
            )
        except ToolHttpError as exc:
            return {"error": str(exc)}
        if not isinstance(data, dict):
            return {"error": "некорректный ответ CoinGecko"}
        change_key = f"{vs}_24h_change"
        for original, coin_id in resolved:
            entry = data.get(coin_id) or {}
            if vs not in entry:
                errors[original] = f"нет курса в {vs}"
                continue
            prices[coin_id] = {
                "price": entry.get(vs),
                "change_24h_pct": entry.get(change_key),
            }
    result: dict[str, Any] = {"vs_currency": vs, "prices": prices}
    if errors:
        result["errors"] = errors
    return result
