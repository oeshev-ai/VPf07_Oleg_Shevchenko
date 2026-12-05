"""Погода через Open-Meteo (без API-ключа)."""

from __future__ import annotations

from typing import Any

from agent.tools.http import ToolHttpError, get_json

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
CURRENT_FIELDS = (
    "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m"
)

SCHEMA = {
    "type": "function",
    "function": {
        "name": "get_weather",
        "description": "Текущая погода и прогноз на сегодня по названию города (Open-Meteo).",
        "parameters": {
            "type": "object",
            "properties": {
                "city": {"type": "string", "description": "Название города"},
            },
            "required": ["city"],
            "additionalProperties": False,
        },
    },
}


def weather_code_description(code: int) -> str:
    """WMO weather_code → русское описание."""
    if code == 0:
        return "ясно"
    if code in {1, 2, 3}:
        return "переменная облачность"
    if code in {45, 48}:
        return "туман"
    if 51 <= code <= 67:
        return "морось/дождь"
    if 71 <= code <= 77:
        return "снег"
    if 80 <= code <= 82:
        return "ливни"
    if 95 <= code <= 99:
        return "гроза"
    return "неизвестно"


def get_weather(city: str) -> dict[str, Any]:
    """Погода по городу: геокодинг + прогноз."""
    try:
        geo = get_json(GEOCODE_URL, params={"name": city, "count": 1, "language": "ru"})
    except ToolHttpError as exc:
        return {"error": str(exc)}
    results = geo.get("results") if isinstance(geo, dict) else None
    if not results:
        return {"error": f"город не найден: {city}"}
    place = results[0]
    lat = place.get("latitude")
    lon = place.get("longitude")
    try:
        forecast = get_json(
            FORECAST_URL,
            params={
                "latitude": lat,
                "longitude": lon,
                "current": CURRENT_FIELDS,
                "daily": "temperature_2m_max,temperature_2m_min",
                "timezone": "auto",
                "forecast_days": 1,
            },
        )
    except ToolHttpError as exc:
        return {"error": str(exc)}
    current = forecast.get("current") or {}
    daily = forecast.get("daily") or {}
    raw_code = current.get("weather_code")
    description = "неизвестно" if raw_code is None else weather_code_description(int(raw_code))
    tmax = daily.get("temperature_2m_max") or [None]
    tmin = daily.get("temperature_2m_min") or [None]
    return {
        "city": place.get("name") or city,
        "country": place.get("country") or "",
        "temperature_c": current.get("temperature_2m"),
        "feels_like_c": current.get("apparent_temperature"),
        "humidity_pct": current.get("relative_humidity_2m"),
        "wind_kmh": current.get("wind_speed_10m"),
        "description": description,
        "today_min_c": tmin[0] if tmin else None,
        "today_max_c": tmax[0] if tmax else None,
    }
