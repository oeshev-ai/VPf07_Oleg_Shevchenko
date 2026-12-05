"""Тесты MemoryStore: roundtrip, атомарность, битый файл, усечение."""

from __future__ import annotations

import json
from pathlib import Path

from agent.config import Settings
from agent.memory import MAX_STORED_MESSAGES, MemoryStore, default_messages, system_prompt


def _settings(tmp_path: Path, *, context_max: int = 4) -> Settings:
    return Settings(
        openai_api_key="sk-test",
        openai_base_url="https://example.test/v1",
        model_name="test",
        memory_path=str(tmp_path / "memory.json"),
        workspace_dir=str(tmp_path / "workspace"),
        max_tool_iterations=8,
        context_max_messages=context_max,
        log_level="INFO",
    )


def _tool_history() -> list[dict]:
    return [
        {"role": "system", "content": system_prompt(today="2026-12-05")},
        {"role": "user", "content": "погода?"},
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "get_weather", "arguments": '{"city":"Казань"}'},
                }
            ],
        },
        {"role": "tool", "tool_call_id": "call_1", "content": '{"temperature_c": -5}'},
        {"role": "assistant", "content": "В Казани -5."},
    ]


def test_roundtrip_with_tool_messages(tmp_path):
    store = MemoryStore(_settings(tmp_path))
    messages = _tool_history()
    store.save(messages)
    loaded = store.load()
    assert loaded[-1]["content"] == "В Казани -5."
    assert loaded[2]["tool_calls"][0]["id"] == "call_1"
    assert loaded[3]["role"] == "tool"
    data = json.loads(Path(store._path).read_text(encoding="utf-8"))
    assert data["version"] == 1
    assert "updated_at" in data


def test_atomic_replace(tmp_path):
    store = MemoryStore(_settings(tmp_path))
    store.save(default_messages())
    path = Path(store._path)
    assert path.exists()
    assert not path.with_suffix(".json.tmp").exists()
    store.save(_tool_history())
    assert json.loads(path.read_text(encoding="utf-8"))["messages"][-1]["role"] == "assistant"


def test_corrupt_file_renamed_to_bak(tmp_path, caplog):
    store = MemoryStore(_settings(tmp_path))
    path = Path(store._path)
    path.write_text("{not-json", encoding="utf-8")
    with caplog.at_level("WARNING"):
        loaded = store.load()
    bak = path.with_suffix(path.suffix + ".bak")
    assert bak.exists()
    assert bak.read_text(encoding="utf-8") == "{not-json"
    assert loaded[0]["role"] == "system"
    assert "Битый memory.json" in caplog.text


def test_missing_file_starts_clean(tmp_path):
    store = MemoryStore(_settings(tmp_path))
    loaded = store.load()
    assert len(loaded) == 1
    assert loaded[0]["role"] == "system"


def test_llm_trim_keeps_system_and_user_boundary(tmp_path):
    store = MemoryStore(_settings(tmp_path, context_max=3))
    messages = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "u1"},
        {"role": "assistant", "content": "a1"},
        {"role": "user", "content": "u2"},
        {
            "role": "assistant",
            "tool_calls": [
                {"id": "c2", "type": "function", "function": {"name": "x", "arguments": "{}"}}
            ],
        },
        {"role": "tool", "tool_call_id": "c2", "content": "{}"},
        {"role": "assistant", "content": "a2"},
    ]
    trimmed = store.messages_for_llm(messages)
    assert trimmed[0]["role"] == "system"
    assert trimmed[1]["role"] == "user"
    assert trimmed[1]["content"] == "u2"
    roles = [m["role"] for m in trimmed]
    assert "tool" in roles
    # нет осиротевшего tool без своего assistant.tool_calls
    tool_idx = roles.index("tool")
    assert roles[tool_idx - 1] == "assistant"
    assert trimmed[tool_idx - 1].get("tool_calls")


def test_llm_trim_does_not_start_on_orphan_tool(tmp_path):
    store = MemoryStore(_settings(tmp_path, context_max=2))
    messages = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "u1"},
        {
            "role": "assistant",
            "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "x", "arguments": "{}"}}
            ],
        },
        {"role": "tool", "tool_call_id": "c1", "content": "{}"},
        {"role": "assistant", "content": "done"},
    ]
    trimmed = store.messages_for_llm(messages)
    assert trimmed[0]["role"] == "system"
    assert trimmed[1]["role"] == "user"
    assert any(m.get("role") == "tool" for m in trimmed) or trimmed[-1]["content"] == "done"


def test_storage_trim_keeps_system(tmp_path):
    store = MemoryStore(_settings(tmp_path))
    messages: list[dict] = [{"role": "system", "content": "sys"}]
    for i in range(MAX_STORED_MESSAGES + 20):
        messages.append({"role": "user", "content": f"u{i}"})
        messages.append({"role": "assistant", "content": f"a{i}"})
    store.save(messages)
    loaded = store.load()
    assert loaded[0]["role"] == "system"
    assert len(loaded) <= MAX_STORED_MESSAGES
    assert loaded[1]["role"] == "user"


def test_corrupt_non_object_root(tmp_path, caplog):
    store = MemoryStore(_settings(tmp_path))
    path = Path(store._path)
    path.write_text("[]", encoding="utf-8")
    with caplog.at_level("WARNING"):
        loaded = store.load()
    assert path.with_suffix(path.suffix + ".bak").exists()
    assert loaded[0]["role"] == "system"


def test_load_refreshes_system_prompt(tmp_path):
    store = MemoryStore(_settings(tmp_path))
    store.save(
        [
            {"role": "system", "content": system_prompt(today="2000-01-01")},
            {"role": "user", "content": "hi"},
            {"role": "assistant", "content": "yo"},
        ]
    )
    loaded = store.load()
    assert loaded[0]["content"] == system_prompt()
    assert "2000-01-01" not in loaded[0]["content"]


def test_load_cuts_at_user_boundary(tmp_path):
    store = MemoryStore(_settings(tmp_path))
    store.save(
        [
            {"role": "system", "content": "old"},
            {"role": "tool", "tool_call_id": "x", "content": "{}"},
            {"role": "user", "content": "hi"},
            {"role": "assistant", "content": "yo"},
        ]
    )
    loaded = store.load()
    assert loaded[1]["role"] == "user"
    assert not any(m.get("role") == "tool" for m in loaded)


def test_reset_rewrites_file(tmp_path):
    store = MemoryStore(_settings(tmp_path))
    store.save(_tool_history())
    reset = store.reset()
    assert len(reset) == 1
    assert store.load()[0]["role"] == "system"
    assert len(store.load()) == 1
