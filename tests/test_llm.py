"""Тесты retry-обёртки LLM."""

from __future__ import annotations

import httpx
import pytest
from openai import APIStatusError, APITimeoutError, AuthenticationError

from agent.llm import LLMAuthError, LLMError, chat_with_retry, create_client


class _FakeCompletions:
    def __init__(self, side_effects: list[object]) -> None:
        self.side_effects = list(side_effects)
        self.calls = 0

    def create(self, **kwargs):
        del kwargs
        self.calls += 1
        effect = self.side_effects.pop(0)
        if isinstance(effect, Exception):
            raise effect
        return effect


class _FakeClient:
    def __init__(self, side_effects: list[object]) -> None:
        self.chat = type("Chat", (), {})()
        self.chat.completions = _FakeCompletions(side_effects)


def _make_request() -> httpx.Request:
    return httpx.Request("POST", "https://example.test/v1/chat/completions")


def _http_response(code: int) -> httpx.Response:
    return httpx.Response(code, request=_make_request())


def _status_error(code: int) -> APIStatusError:
    return APIStatusError("err", response=_http_response(code), body=None)


def test_retry_on_timeout_then_ok(mocker):
    mocker.patch("agent.llm.time.sleep")
    ok = object()
    client = _FakeClient([APITimeoutError(request=_make_request()), ok])
    assert chat_with_retry(client, "m", []) is ok
    assert client.chat.completions.calls == 2


def test_retry_on_429_and_500(mocker):
    mocker.patch("agent.llm.time.sleep")
    ok = object()
    client = _FakeClient([_status_error(429), _status_error(503), ok])
    assert chat_with_retry(client, "m", []) is ok
    assert client.chat.completions.calls == 3


def test_401_no_retry():
    client = _FakeClient([_status_error(401)])
    with pytest.raises(LLMAuthError, match="OPENAI_API_KEY"):
        chat_with_retry(client, "m", [])
    assert client.chat.completions.calls == 1


def test_authentication_error_no_retry():
    err = AuthenticationError("nope", response=_http_response(401), body=None)
    client = _FakeClient([err])
    with pytest.raises(LLMAuthError):
        chat_with_retry(client, "m", [])
    assert client.chat.completions.calls == 1


def test_non_retryable_http_error():
    client = _FakeClient([_status_error(400)])
    with pytest.raises(LLMError, match="HTTP 400"):
        chat_with_retry(client, "m", [])
    assert client.chat.completions.calls == 1


def test_exhausted_retries(mocker):
    mocker.patch("agent.llm.time.sleep")
    client = _FakeClient([_status_error(429), _status_error(429), _status_error(429)])
    with pytest.raises(LLMError, match="3 попыток"):
        chat_with_retry(client, "m", [])
    assert client.chat.completions.calls == 3


def test_create_client(settings):
    client = create_client(settings)
    assert client.api_key == "sk-test"
    assert client.max_retries == 0
    timeout = client.timeout
    assert timeout == 30.0 or getattr(timeout, "connect", None) == 30.0 or float(timeout) == 30.0
