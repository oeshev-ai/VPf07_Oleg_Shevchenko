"""Загрузка настроек из окружения и .env."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

DEFAULT_BASE_URL = "https://api.openai.com/v1"
DEFAULT_MODEL = "gpt-4o-mini"
DEFAULT_MEMORY_PATH = "memory.json"
DEFAULT_WORKSPACE_DIR = "workspace"
DEFAULT_MAX_TOOL_ITERATIONS = 8
DEFAULT_CONTEXT_MAX_MESSAGES = 40
DEFAULT_LOG_LEVEL = "INFO"
DEFAULT_MEMORY_DIR = "data/memory"
DEFAULT_WORKSPACE_ROOT = "data/workspace"
DEFAULT_MAX_CONCURRENT_RUNS = 4


class ConfigError(ValueError):
    """Некорректная конфигурация агента."""


@dataclass(frozen=True)
class Settings:
    """Настройки агента из переменных окружения."""

    openai_api_key: str
    openai_base_url: str
    model_name: str
    memory_path: str
    workspace_dir: str
    max_tool_iterations: int
    context_max_messages: int
    log_level: str
    bot_token: str = ""
    memory_dir: str = DEFAULT_MEMORY_DIR
    workspace_root: str = DEFAULT_WORKSPACE_ROOT
    allowed_user_ids: frozenset[int] = field(default_factory=frozenset)
    max_concurrent_runs: int = DEFAULT_MAX_CONCURRENT_RUNS


def _require_int(name: str, raw: str, default: int) -> int:
    value = raw.strip() if raw else str(default)
    try:
        parsed = int(value)
    except ValueError as exc:
        raise ConfigError(f"{name} должен быть целым числом, получено: {raw!r}") from exc
    if parsed < 1:
        raise ConfigError(f"{name} должен быть >= 1, получено: {parsed}")
    return parsed


def parse_allowed_user_ids(raw: str) -> frozenset[int]:
    """Разобрать ALLOWED_USER_IDS: пусто = все, иначе список id через запятую."""
    text = (raw or "").strip()
    if not text:
        return frozenset()
    ids: list[int] = []
    for part in text.split(","):
        token = part.strip()
        if not token:
            continue
        try:
            ids.append(int(token))
        except ValueError as exc:
            raise ConfigError(f"ALLOWED_USER_IDS содержит невалидное значение: {token!r}") from exc
    return frozenset(ids)


def setup_logging(level_name: str) -> None:
    """Настроить корневой логгер пакета agent."""
    level = getattr(logging, level_name.upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


def load_settings(*, dotenv_path: str | None = None) -> Settings:
    """Загрузить Settings из .env и окружения.

    Пустой OPENAI_API_KEY приводит к ConfigError, а не к traceback SDK.
    """
    load_dotenv(dotenv_path=dotenv_path, override=False)

    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise ConfigError("Не задан OPENAI_API_KEY. Скопируйте .env.example в .env и укажите ключ.")

    log_level = os.getenv("LOG_LEVEL", DEFAULT_LOG_LEVEL).strip() or DEFAULT_LOG_LEVEL
    settings = Settings(
        openai_api_key=api_key,
        openai_base_url=os.getenv("OPENAI_BASE_URL", DEFAULT_BASE_URL).strip() or DEFAULT_BASE_URL,
        model_name=os.getenv("MODEL_NAME", DEFAULT_MODEL).strip() or DEFAULT_MODEL,
        memory_path=os.getenv("MEMORY_PATH", DEFAULT_MEMORY_PATH).strip() or DEFAULT_MEMORY_PATH,
        workspace_dir=(
            os.getenv("WORKSPACE_DIR", DEFAULT_WORKSPACE_DIR).strip() or DEFAULT_WORKSPACE_DIR
        ),
        max_tool_iterations=_require_int(
            "MAX_TOOL_ITERATIONS",
            os.getenv("MAX_TOOL_ITERATIONS", ""),
            DEFAULT_MAX_TOOL_ITERATIONS,
        ),
        context_max_messages=_require_int(
            "CONTEXT_MAX_MESSAGES",
            os.getenv("CONTEXT_MAX_MESSAGES", ""),
            DEFAULT_CONTEXT_MAX_MESSAGES,
        ),
        log_level=log_level,
        bot_token=os.getenv("BOT_TOKEN", "").strip(),
        memory_dir=os.getenv("MEMORY_DIR", DEFAULT_MEMORY_DIR).strip() or DEFAULT_MEMORY_DIR,
        workspace_root=(
            os.getenv("WORKSPACE_ROOT", DEFAULT_WORKSPACE_ROOT).strip() or DEFAULT_WORKSPACE_ROOT
        ),
        allowed_user_ids=parse_allowed_user_ids(os.getenv("ALLOWED_USER_IDS", "")),
        max_concurrent_runs=_require_int(
            "MAX_CONCURRENT_RUNS",
            os.getenv("MAX_CONCURRENT_RUNS", ""),
            DEFAULT_MAX_CONCURRENT_RUNS,
        ),
    )
    setup_logging(settings.log_level)
    return settings
