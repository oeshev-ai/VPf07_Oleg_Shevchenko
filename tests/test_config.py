"""Тесты загрузки конфигурации."""

from __future__ import annotations

import pytest

from agent.config import ConfigError, load_settings, parse_allowed_user_ids


def test_load_settings_requires_api_key(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text("MODEL_NAME=gpt-test\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="OPENAI_API_KEY"):
        load_settings(dotenv_path=str(env_file))


def test_load_settings_ok(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://example.test/v1")
    monkeypatch.setenv("MODEL_NAME", "test-model")
    monkeypatch.setenv("MEMORY_PATH", "mem.json")
    monkeypatch.setenv("WORKSPACE_DIR", "ws")
    monkeypatch.setenv("MAX_TOOL_ITERATIONS", "4")
    monkeypatch.setenv("CONTEXT_MAX_MESSAGES", "10")
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    monkeypatch.setenv("ALLOWED_USER_IDS", "1,2")
    monkeypatch.setenv("MEMORY_DIR", "data/m")
    monkeypatch.setenv("WORKSPACE_ROOT", "data/w")
    monkeypatch.setenv("MAX_CONCURRENT_RUNS", "3")
    settings = load_settings(dotenv_path=str(tmp_path / "missing.env"))
    assert settings.openai_api_key == "sk-test"
    assert settings.model_name == "test-model"
    assert settings.max_tool_iterations == 4
    assert settings.context_max_messages == 10
    assert settings.bot_token == ""
    assert settings.allowed_user_ids == frozenset({1, 2})
    assert settings.max_concurrent_runs == 3
    assert settings.memory_dir == "data/m"
    assert settings.workspace_root == "data/w"


def test_parse_allowed_user_ids_empty():
    assert parse_allowed_user_ids("") == frozenset()
    assert parse_allowed_user_ids("  ") == frozenset()


def test_parse_allowed_user_ids_ok():
    assert parse_allowed_user_ids("123456, 789012") == frozenset({123456, 789012})


def test_parse_allowed_user_ids_invalid():
    with pytest.raises(ConfigError, match="ALLOWED_USER_IDS"):
        parse_allowed_user_ids("123,abc")


def test_load_settings_bad_int(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("MAX_TOOL_ITERATIONS", "nope")
    with pytest.raises(ConfigError, match="целым"):
        load_settings(dotenv_path=str(tmp_path / "x.env"))


def test_load_settings_int_too_small(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("CONTEXT_MAX_MESSAGES", "0")
    with pytest.raises(ConfigError, match=">= 1"):
        load_settings(dotenv_path=str(tmp_path / "x.env"))
