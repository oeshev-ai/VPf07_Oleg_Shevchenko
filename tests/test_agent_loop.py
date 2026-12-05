"""Тесты цикла агента на фейковом клиенте."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

from agent.core import Agent, _message_to_dict
from agent.memory import MemoryStore
from tests.fakes import FakeClient, FakeMessage, FakeToolCall


def test_tool_then_final_text(settings, tmp_path):
    notes = Path(settings.workspace_dir) / "notes.txt"
    script = [
        FakeMessage(
            tool_calls=[
                FakeToolCall(
                    "call_1",
                    "write_file",
                    json.dumps({"path": "notes.txt", "content": "hello"}),
                )
            ]
        ),
        FakeMessage(content="Записал notes.txt"),
    ]
    memory = MemoryStore(settings)
    agent = Agent(settings, memory, FakeClient(script))
    seen: list[tuple[str, str]] = []
    results: list[tuple[str, dict]] = []
    text = agent.run(
        "сохрани hello",
        on_tool_call=lambda n, a: seen.append((n, a)),
        on_tool_result=lambda n, r: results.append((n, r)),
    )
    assert text == "Записал notes.txt"
    assert results[0][0] == "write_file"
    assert results[0][1]["path"] == "notes.txt"
    assert notes.read_text(encoding="utf-8") == "hello"
    assert seen[0][0] == "write_file"
    stored = memory.load()
    roles = [m["role"] for m in stored]
    assert roles[0] == "system"
    assert "user" in roles
    assert "tool" in roles
    tool_idx = roles.index("tool")
    assert roles[tool_idx - 1] == "assistant"
    assert stored[tool_idx]["tool_call_id"] == "call_1"
    assert stored[-1]["content"] == "Записал notes.txt"
    # память на диске
    assert Path(settings.memory_path).exists()


def test_iteration_limit_forces_final(settings):
    settings_limit = replace(settings, max_tool_iterations=1)
    script = [
        FakeMessage(
            tool_calls=[FakeToolCall("c1", "calculate", json.dumps({"expression": "1+1"}))]
        ),
        FakeMessage(content="Итог: 2"),
    ]
    memory = MemoryStore(settings_limit)
    agent = Agent(settings_limit, memory, FakeClient(script))
    text = agent.run("посчитай")
    assert text == "Итог: 2"
    stored = memory.load()
    assert not any("Лимит вызовов" in str(m.get("content")) for m in stored)
    calls = agent.client.chat.completions.calls
    assert calls[-1].get("tool_choice") == "none"
    sent = calls[-1]["messages"]
    assert any("Лимит вызовов" in str(m.get("content")) for m in sent)


def test_message_to_dict_without_model_dump():
    class _Fn:
        name = "x"
        arguments = "{}"

    class _Tc:
        id = "1"
        function = _Fn()

    class _Msg:
        role = "assistant"
        content = None
        tool_calls = [_Tc()]

    dumped = _message_to_dict(_Msg())
    assert dumped["role"] == "assistant"
    assert dumped["tool_calls"][0]["id"] == "1"
    assert dumped["tool_calls"][0]["function"]["name"] == "x"
    assert dumped["tool_calls"][0]["function"]["arguments"] == "{}"


def test_plain_answer_no_tools(settings):
    memory = MemoryStore(settings)
    agent = Agent(settings, memory, FakeClient([FakeMessage(content="привет")]))
    assert agent.run("hi") == "привет"
    assert len(agent.client.chat.completions.calls) == 1
