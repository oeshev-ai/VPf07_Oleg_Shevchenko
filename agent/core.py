"""Цикл агента: function calling без агентных фреймворков."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from typing import Any

from agent.config import Settings
from agent.llm import chat_with_retry
from agent.memory import MemoryStore
from agent.tools import TOOL_SCHEMAS, configure, dispatch

logger = logging.getLogger(__name__)

TOOL_RESULT_MAX_CHARS = 8000
FINAL_ANSWER_HINT = (
    "Лимит вызовов инструментов исчерпан. Дай финальный ответ пользователю, не вызывая инструменты."
)

ToolCallHook = Callable[[str, str], None]


class Agent:
    """Агент с ручным циклом tool calls."""

    def __init__(self, settings: Settings, memory: MemoryStore, client: Any) -> None:
        self.settings = settings
        self.memory = memory
        self.client = client
        configure(settings.workspace_dir)

    def run(self, user_input: str, *, on_tool_call: ToolCallHook | None = None) -> str:
        """Обработать реплику пользователя и вернуть финальный текст."""
        messages = self.memory.load()
        messages.append({"role": "user", "content": user_input})

        reached_limit = True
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
                reached_limit = False
                break
            for tc in tool_calls:
                name = tc.function.name
                arguments = tc.function.arguments or "{}"
                if on_tool_call is not None:
                    on_tool_call(name, arguments)
                result = dispatch(name, arguments)
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": json.dumps(result, ensure_ascii=False)[:TOOL_RESULT_MAX_CHARS],
                    }
                )
        else:
            if reached_limit:
                messages.append({"role": "user", "content": FINAL_ANSWER_HINT})
                resp = chat_with_retry(
                    self.client,
                    self.settings.model_name,
                    self.memory.messages_for_llm(messages),
                    tools=TOOL_SCHEMAS,
                    tool_choice="none",
                )
                messages.append(_message_to_dict(resp.choices[0].message))

        self.memory.save(messages)
        last = messages[-1]
        content = last.get("content")
        return content if isinstance(content, str) else ""


def _message_to_dict(msg: Any) -> dict[str, Any]:
    if hasattr(msg, "model_dump"):
        dumped = msg.model_dump(exclude_none=True)
        dumped.setdefault("role", "assistant")
        return dumped
    data: dict[str, Any] = {"role": getattr(msg, "role", "assistant")}
    content = getattr(msg, "content", None)
    if content is not None:
        data["content"] = content
    tool_calls = getattr(msg, "tool_calls", None)
    if tool_calls:
        dumped_calls = []
        for tc in tool_calls:
            if hasattr(tc, "model_dump"):
                dumped_calls.append(tc.model_dump(exclude_none=True))
            else:
                dumped_calls.append(tc)
        data["tool_calls"] = dumped_calls
    return data
