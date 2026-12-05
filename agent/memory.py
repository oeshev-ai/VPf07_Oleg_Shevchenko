"""Хранение истории диалога в memory.json."""

from __future__ import annotations

import json
import logging
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from agent.config import Settings

logger = logging.getLogger(__name__)

MEMORY_VERSION = 1
MAX_STORED_MESSAGES = 1000
Message = dict[str, Any]


def system_prompt(*, today: str | None = None) -> str:
    """Системный промпт с текущей датой."""
    date_str = today or datetime.now().date().isoformat()
    return (
        f"Ты — полезный AI-ассистент. Сегодня {date_str}. "
        "Отвечай на языке пользователя. Для актуальных данных (новости, погода, курсы) "
        "обязательно используй инструменты, не выдумывай факты. В ответах по результатам "
        "поиска указывай источники (URL). Файлы доступны только внутри песочницы workspace. "
        "Если инструмент вернул error — сообщи пользователю понятным языком или попробуй "
        "другой подход."
    )


def default_messages(*, today: str | None = None) -> list[Message]:
    """Начальная история: только system."""
    return [{"role": "system", "content": system_prompt(today=today)}]


def format_history(messages: list[Message], n: int = 10) -> str:
    """Краткий дамп последних сообщений для /history."""
    relevant = [m for m in messages if m.get("role") != "system"]
    slice_ = relevant[-n:]
    parts: list[str] = []
    for msg in slice_:
        role = msg.get("role", "?")
        if role == "tool":
            content = str(msg.get("content", ""))[:120]
            parts.append(f"[tool {msg.get('tool_call_id', '')}] {content}")
            continue
        if msg.get("tool_calls"):
            names = []
            for tc in msg["tool_calls"]:
                fn = tc.get("function") if isinstance(tc, dict) else None
                names.append((fn or {}).get("name", "?"))
            parts.append(f"[assistant] tool_calls: {', '.join(names)}")
            continue
        content = str(msg.get("content") or "")
        if len(content) > 240:
            content = content[:237] + "..."
        parts.append(f"[{role}] {content}")
    return "\n".join(parts) if parts else "(история пуста)"


class MemoryStore:
    """Load/save/trim истории в формате OpenAI chat messages."""

    def __init__(self, settings: Settings) -> None:
        self._path = Path(settings.memory_path)
        self._context_max = settings.context_max_messages

    def load(self) -> list[Message]:
        """Прочитать историю. Битый JSON → .bak и чистый старт."""
        if not self._path.exists():
            return default_messages()
        try:
            raw = self._path.read_text(encoding="utf-8")
            data = json.loads(raw)
        except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
            self._quarantine_corrupt(exc)
            return default_messages()
        if not isinstance(data, dict):
            self._quarantine_corrupt(ValueError("корень memory.json не объект"))
            return default_messages()
        messages = data.get("messages")
        if not isinstance(messages, list) or not messages:
            return default_messages()
        cleaned = [m for m in messages if isinstance(m, dict) and "role" in m]
        if not cleaned or cleaned[0].get("role") != "system":
            cleaned = default_messages() + cleaned
        system, rest = _system_and_rest(cleaned)
        system[0] = {**system[0], "content": system_prompt()}
        rest = _cut_at_user_boundary(rest)
        return system + rest

    def save(self, messages: list[Message]) -> None:
        """Атомарно записать историю, усечённую до MAX_STORED_MESSAGES."""
        trimmed = _trim_for_storage(messages, MAX_STORED_MESSAGES)
        payload = {
            "version": MEMORY_VERSION,
            "updated_at": datetime.now(UTC).isoformat(),
            "messages": trimmed,
        }
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self._path.with_suffix(self._path.suffix + ".tmp")
        tmp_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(tmp_path, self._path)

    def reset(self) -> list[Message]:
        """Очистить историю и сохранить новый system prompt."""
        messages = default_messages()
        self.save(messages)
        return messages

    def messages_for_llm(self, messages: list[Message]) -> list[Message]:
        """System + последние сообщения, обрезка только по границе user."""
        return _trim_for_llm(messages, self._context_max)

    def _quarantine_corrupt(self, exc: Exception) -> None:
        bak = self._path.with_suffix(self._path.suffix + ".bak")
        try:
            os.replace(self._path, bak)
            logger.warning(
                "Битый memory.json переименован в %s (%s). Начинаем с чистой истории.",
                bak,
                exc,
            )
        except OSError:
            logger.warning("Не удалось переименовать битый memory.json: %s", exc)


def _system_and_rest(messages: list[Message]) -> tuple[list[Message], list[Message]]:
    system: list[Message] = []
    rest: list[Message] = []
    for msg in messages:
        if msg.get("role") == "system" and not rest:
            system.append(msg)
        else:
            rest.append(msg)
    if not system:
        system = default_messages()
    return system, rest


def _cut_at_user_boundary(window: list[Message]) -> list[Message]:
    """Убрать ведущие сообщения, пока окно не начнётся с user."""
    idx = 0
    while idx < len(window) and window[idx].get("role") != "user":
        idx += 1
    return window[idx:] if idx < len(window) else []


def _trim_for_storage(messages: list[Message], max_messages: int) -> list[Message]:
    system, rest = _system_and_rest(messages)
    budget = max(max_messages - len(system), 0)
    if len(rest) <= budget:
        return system + rest
    window = rest[-budget:]
    window = _cut_at_user_boundary(window)
    return system + window


def _trim_for_llm(messages: list[Message], context_max: int) -> list[Message]:
    system, rest = _system_and_rest(messages)
    if len(rest) <= context_max:
        return system + rest
    window = rest[-context_max:]
    if window and window[0].get("role") != "user":
        start = len(rest) - context_max
        while start > 0 and rest[start].get("role") != "user":
            start -= 1
        if rest[start].get("role") == "user":
            window = rest[start:]
        else:
            window = _cut_at_user_boundary(window)
    return system + window
