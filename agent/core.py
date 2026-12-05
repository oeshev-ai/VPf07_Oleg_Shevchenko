"""Цикл агента: function calling без агентных фреймворков."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from typing import Any

from agent.config import Settings
from agent.llm import chat_with_retry
from agent.memory import MemoryStore
from agent.tools import TOOL_SCHEMAS, dispatch

logger = logging.getLogger(__name__)

TOOL_RESULT_MAX_CHARS = 8000
FINAL_ANSWER_HINT = (
    "Лимит вызовов инструментов исчерпан. Дай финальный ответ пользователю, не вызывая инструменты."
)

ToolCallHook = Callable[[str, str], None]
ToolResultHook = Callable[[str, dict[str, Any]], None]


class Agent:
    """Агент с ручным циклом tool calls."""

    def __init__(self, settings: Settings, memory: MemoryStore, client: Any) -> None:
        self.settings = settings
        self.memory = memory
        self.client = client

    def run(
        self,
        user_input: str,
        *,
        on_tool_call: ToolCallHook | None = None,
        on_tool_result: ToolResultHook | None = None,
    ) -> str:
        """Обработать реплику пользователя и вернуть финальный текст."""
        messages = self.memory.load()
        messages.append({"role": "user", "content": user_input})

        for _ in range(self.settings.max_tool_iterations):
            resp = chat_with_retry(
                self.client,
                self.settings.model_name,
                self.memory.messages_for_llm(messages),
                tools=TOOL_SCHEMAS,
            )
            msg = resp.choices[0].message
            messages.append(_message_to_dict(msg))
            tool_calls = getattr(msg, "tool_calls", None) or []
            if not tool_calls:
                break
            for tc in tool_calls:
                name = tc.function.name
                arguments = tc.function.arguments or "{}"
                if on_tool_call is not None:
                    on_tool_call(name, arguments)
                result = dispatch(name, arguments)
                if on_tool_result is not None:
                    on_tool_result(name, result)
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": json.dumps(result, ensure_ascii=False)[:TOOL_RESULT_MAX_CHARS],
                    }
                )
        else:
            ephemeral = self.memory.messages_for_llm(messages) + [
                {"role": "user", "content": FINAL_ANSWER_HINT}
            ]
            resp = chat_with_retry(
                self.client,
                self.settings.model_name,
                ephemeral,
                tools=TOOL_SCHEMAS,
                tool_choice="none",
            )
            messages.append(_message_to_dict(resp.choices[0].message))

        self.memory.save(messages)
        last = messages[-1]
        content = last.get("content")
        return content if isinstance(content, str) else ""


def _object_fields(obj: Any) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    for cls in type(obj).__mro__:
        if cls is object:
            break
        for key, value in cls.__dict__.items():
            if key.startswith("_") or callable(value):
                continue
            if isinstance(value, classmethod | staticmethod | property):
                continue
            try:
                fields[key] = getattr(obj, key)
            except AttributeError:
                continue
    instance = getattr(obj, "__dict__", None)
    if isinstance(instance, dict):
        fields.update({key: value for key, value in instance.items() if not key.startswith("_")})
    return fields


def _to_plain(obj: Any) -> Any:
    """Рекурсивно привести объекты SDK (tool_calls и вложенности) к dict/list."""
    if obj is None or isinstance(obj, str | int | float | bool):
        return obj
    if isinstance(obj, dict):
        return {key: _to_plain(value) for key, value in obj.items()}
    if isinstance(obj, list | tuple):
        return [_to_plain(item) for item in obj]
    if hasattr(obj, "model_dump"):
        return _to_plain(obj.model_dump(exclude_none=True))
    fields = _object_fields(obj)
    if fields:
        return {key: _to_plain(value) for key, value in fields.items()}
    return obj


def _message_to_dict(msg: Any) -> dict[str, Any]:
    if hasattr(msg, "model_dump"):
        dumped = _to_plain(msg.model_dump(exclude_none=True))
        if isinstance(dumped, dict):
            dumped.setdefault("role", "assistant")
            return dumped
    data: dict[str, Any] = {"role": getattr(msg, "role", "assistant")}
    content = getattr(msg, "content", None)
    if content is not None:
        data["content"] = content
    tool_calls = getattr(msg, "tool_calls", None)
    if tool_calls:
        data["tool_calls"] = _to_plain(tool_calls)
    return data
