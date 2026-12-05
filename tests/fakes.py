"""Фейковый OpenAI-клиент со скриптованными ответами."""

from __future__ import annotations

from typing import Any


class FakeFunction:
    def __init__(self, name: str, arguments: str) -> None:
        self.name = name
        self.arguments = arguments

    def model_dump(self, exclude_none: bool = True) -> dict[str, Any]:
        return {"name": self.name, "arguments": self.arguments}


class FakeToolCall:
    def __init__(self, call_id: str, name: str, arguments: str) -> None:
        self.id = call_id
        self.type = "function"
        self.function = FakeFunction(name, arguments)

    def model_dump(self, exclude_none: bool = True) -> dict[str, Any]:
        return {
            "id": self.id,
            "type": self.type,
            "function": self.function.model_dump(exclude_none=exclude_none),
        }


class FakeMessage:
    def __init__(
        self,
        content: str | None = None,
        tool_calls: list[FakeToolCall] | None = None,
    ) -> None:
        self.role = "assistant"
        self.content = content
        self.tool_calls = tool_calls

    def model_dump(self, exclude_none: bool = True) -> dict[str, Any]:
        data: dict[str, Any] = {"role": self.role, "content": self.content}
        if self.tool_calls:
            data["tool_calls"] = [
                tc.model_dump(exclude_none=exclude_none) for tc in self.tool_calls
            ]
        if exclude_none:
            return {k: v for k, v in data.items() if v is not None}
        return data


class FakeChoice:
    def __init__(self, message: FakeMessage) -> None:
        self.message = message


class FakeResponse:
    def __init__(self, message: FakeMessage) -> None:
        self.choices = [FakeChoice(message)]


class FakeCompletions:
    def __init__(self, script: list[FakeMessage]) -> None:
        self.script = list(script)
        self.calls: list[dict[str, Any]] = []

    def create(self, **kwargs: Any) -> FakeResponse:
        self.calls.append(kwargs)
        if not self.script:
            raise AssertionError("неожиданный вызов LLM: скрипт пуст")
        return FakeResponse(self.script.pop(0))


class FakeChat:
    def __init__(self, script: list[FakeMessage]) -> None:
        self.completions = FakeCompletions(script)


class FakeClient:
    def __init__(self, script: list[FakeMessage]) -> None:
        self.chat = FakeChat(script)
