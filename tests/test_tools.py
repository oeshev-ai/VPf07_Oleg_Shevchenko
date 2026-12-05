"""Тесты инструментов: search, weather, crypto, fiat, qr, calculator, dispatch."""

from __future__ import annotations

import httpx
import pytest
import respx

from agent.tools import HANDLERS, dispatch
from agent.tools import files as files_mod
from agent.tools.calculator import calculate
from agent.tools.crypto import PRICE_URL, SEARCH_URL, get_crypto_price
from agent.tools.fiat import get_fiat_rates
from agent.tools.http import RETRY_PAUSE_SECONDS, ToolHttpError, get_json
from agent.tools.qr import generate_qr
from agent.tools.weather import FORECAST_URL, GEOCODE_URL, get_weather, weather_code_description
from agent.tools.web_search import web_search


def test_web_search_normalizes(mocker):
    instance = mocker.MagicMock()
    instance.__enter__.return_value = instance
    instance.__exit__.return_value = False
    instance.text.return_value = [
        {"title": "T", "href": "https://ex.test", "body": "snippet"},
    ]
    mocker.patch("agent.tools.web_search.DDGS", return_value=instance)
    result = web_search("query", max_results=3)
    assert result["results"][0] == {
        "title": "T",
        "url": "https://ex.test",
        "snippet": "snippet",
    }
    instance.text.assert_called_once()


def test_web_search_empty(mocker):
    instance = mocker.MagicMock()
    instance.__enter__.return_value = instance
    instance.__exit__.return_value = False
    instance.text.return_value = []
    mocker.patch("agent.tools.web_search.DDGS", return_value=instance)
    result = web_search("zzz")
    assert result["results"] == []
    assert result["note"] == "ничего не найдено"


def test_web_search_exception(mocker):
    mocker.patch("agent.tools.web_search.DDGS", side_effect=RuntimeError("boom"))
    result = web_search("q")
    assert result["error"] == "ошибка поиска: boom"


@respx.mock
def test_weather_ok():
    respx.get(GEOCODE_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "results": [
                    {
                        "name": "Казань",
                        "country": "Россия",
                        "latitude": 55.79,
                        "longitude": 49.11,
                    }
                ]
            },
        )
    )
    respx.get(FORECAST_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "current": {
                    "temperature_2m": -5.0,
                    "apparent_temperature": -8.0,
                    "relative_humidity_2m": 80,
                    "weather_code": 71,
                    "wind_speed_10m": 12.0,
                },
                "daily": {"temperature_2m_max": [-2.0], "temperature_2m_min": [-10.0]},
            },
        )
    )
    result = get_weather("Казань")
    assert result["city"] == "Казань"
    assert result["temperature_c"] == -5.0
    assert result["description"] == "снег"
    assert result["today_min_c"] == -10.0


@respx.mock
def test_weather_unknown_city():
    respx.get(GEOCODE_URL).mock(return_value=httpx.Response(200, json={"results": []}))
    result = get_weather("Неттакогорода")
    assert result["error"] == "город не найден: Неттакогорода"


def test_weather_code_mapping():
    assert weather_code_description(0) == "ясно"
    assert weather_code_description(2) == "переменная облачность"
    assert weather_code_description(45) == "туман"
    assert weather_code_description(61) == "морось/дождь"
    assert weather_code_description(81) == "ливни"
    assert weather_code_description(95) == "гроза"


@respx.mock
def test_weather_missing_code_unknown():
    respx.get(GEOCODE_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "results": [{"name": "Казань", "country": "Россия", "latitude": 1, "longitude": 2}]
            },
        )
    )
    respx.get(FORECAST_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "current": {
                    "temperature_2m": 1.0,
                    "apparent_temperature": 1.0,
                    "relative_humidity_2m": 50,
                    "wind_speed_10m": 3.0,
                },
                "daily": {"temperature_2m_max": [2.0], "temperature_2m_min": [0.0]},
            },
        )
    )
    assert get_weather("Казань")["description"] == "неизвестно"


@respx.mock
def test_crypto_symbol_mapping():
    respx.get(PRICE_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "bitcoin": {"usd": 97000.1, "usd_24h_change": 2.3},
                "ethereum": {"usd": 3500.0, "usd_24h_change": -1.1},
            },
        )
    )
    result = get_crypto_price(["btc", "eth"])
    assert result["prices"]["bitcoin"]["price"] == 97000.1
    assert result["prices"]["ethereum"]["change_24h_pct"] == -1.1


@respx.mock
def test_crypto_search_fallback():
    respx.get(SEARCH_URL).mock(
        return_value=httpx.Response(
            200,
            json={"coins": [{"id": "pepe", "name": "Pepe"}]},
        )
    )
    respx.get(PRICE_URL).mock(
        return_value=httpx.Response(
            200,
            json={"pepe": {"usd": 0.01, "usd_24h_change": 5.0}},
        )
    )
    result = get_crypto_price(["pepe"])
    assert "pepe" in result["prices"]


@respx.mock
def test_crypto_429_retry_then_error(mocker):
    sleeper = mocker.patch("agent.tools.http.time.sleep")
    route = respx.get(PRICE_URL).mock(return_value=httpx.Response(429, json={"error": "rate"}))
    result = get_crypto_price(["btc"])
    assert "429" in result["error"]
    assert route.call_count == 2
    sleeper.assert_called_once_with(RETRY_PAUSE_SECONDS)


@respx.mock
def test_fiat_filters_and_unknown():
    respx.get("https://open.er-api.com/v6/latest/USD").mock(
        return_value=httpx.Response(
            200,
            json={
                "result": "success",
                "base_code": "USD",
                "rates": {"EUR": 0.92, "RUB": 92.5},
                "time_last_update_utc": "Fri, 05 Dec 2026 00:00:01 +0000",
            },
        )
    )
    result = get_fiat_rates("USD", ["EUR", "XYZ"])
    assert result["rates"] == {"EUR": 0.92}
    assert result["unknown"] == ["XYZ"]
    assert "updated_at" in result


def test_qr_png_magic_and_sandbox(tmp_path):
    files_mod.set_workspace(tmp_path)
    result = generate_qr("https://example.com", "code.png")
    path = tmp_path / "code.png"
    assert path.exists()
    assert path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert result["data"] == "https://example.com"
    denied = generate_qr("x", "../evil.png")
    assert denied["error"] == "доступ запрещён"


def test_calculator_ok_and_unsafe():
    assert calculate("2+2*2")["result"] == 6
    assert "error" in calculate("__import__('os')")
    assert "error" in calculate("open('x')")
    assert "error" in calculate("os.system('ls')")
    assert calculate("sqrt(9)")["result"] == 3


def test_dispatch_unknown_and_bad_json():
    assert "неизвестный инструмент" in dispatch("nope", "{}")["error"]
    assert "невалидный JSON" in dispatch("calculate", "{")["error"]
    result = dispatch("calculate", '{"expression": "1+1"}')
    assert result["result"] == 2
    assert "JSON-объектом" in dispatch("calculate", "[1]")["error"]
    assert "некорректные аргументы" in dispatch("calculate", "{}")["error"]


def test_dispatch_handler_exception(monkeypatch):
    def _boom(**kwargs):
        raise RuntimeError("fail-tool")

    monkeypatch.setitem(HANDLERS, "boom", _boom)
    assert dispatch("boom", "{}")["error"] == "fail-tool"


def test_dispatch_non_dict_result(monkeypatch):
    monkeypatch.setitem(HANDLERS, "weird", lambda **k: ["nope"])
    assert "не объект" in dispatch("weird", "{}")["error"]


def test_crypto_empty_list():
    assert "пуст" in get_crypto_price([])["error"]


@respx.mock
def test_crypto_unknown_keeps_others():
    respx.get(SEARCH_URL).mock(return_value=httpx.Response(200, json={"coins": []}))
    respx.get(PRICE_URL).mock(
        return_value=httpx.Response(
            200,
            json={"bitcoin": {"usd": 1.0, "usd_24h_change": 0.0}},
        )
    )
    result = get_crypto_price(["btc", "unknowncoinxyz"])
    assert "bitcoin" in result["prices"]
    assert "unknowncoinxyz" in result["errors"]
    assert "bitcoin" not in result["errors"]


@respx.mock
def test_crypto_missing_price_uses_original_symbol():
    respx.get(PRICE_URL).mock(return_value=httpx.Response(200, json={"bitcoin": {"eur": 1.0}}))
    result = get_crypto_price(["btc"], vs_currency="usd")
    assert result["errors"]["btc"] == "нет курса в usd"
    assert "bitcoin" not in result["errors"]


def test_http_timeout(mocker):
    class _Client:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, *args, **kwargs):
            raise httpx.TimeoutException("t")

    mocker.patch("agent.tools.http.httpx.Client", return_value=_Client())
    with pytest.raises(ToolHttpError, match="таймаут"):
        get_json("https://example.test")


def test_calculator_functions_and_pi():
    assert abs(calculate("sin(0)")["result"]) < 1e-9
    assert calculate("round(pi, 2)")["result"] == 3.14
    assert "error" in calculate("True")


def test_files_reject_bad_mode_and_size(tmp_path):
    files_mod.set_workspace(tmp_path)
    assert "mode" in files_mod.write_file("x.txt", "a", mode="x")["error"]  # type: ignore[arg-type]
    huge = "a" * (files_mod.MAX_WRITE_BYTES + 1)
    assert "лимит" in files_mod.write_file("x.txt", huge)["error"]
    files_mod.write_file("cap.txt", "a" * files_mod.MAX_WRITE_BYTES)
    assert "лимит" in files_mod.write_file("cap.txt", "x", mode="a")["error"]


@respx.mock
def test_fiat_error_result():
    respx.get("https://open.er-api.com/v6/latest/ZZZ").mock(
        return_value=httpx.Response(200, json={"result": "error", "error-type": "unsupported-code"})
    )
    assert "error" in get_fiat_rates("ZZZ", ["EUR"])


@respx.mock
def test_weather_http_error():
    respx.get(GEOCODE_URL).mock(return_value=httpx.Response(500, json={"error": "x"}))
    assert "HTTP" in get_weather("Казань")["error"]
