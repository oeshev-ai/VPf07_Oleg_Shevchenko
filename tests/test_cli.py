"""Тесты CLI: команды, one-shot, REPL."""

from __future__ import annotations

from io import StringIO

from rich.console import Console

from agent.cli import format_history, handle_command, main, run_oneshot, run_repl
from agent.config import ConfigError
from agent.core import Agent
from agent.memory import MemoryStore, default_messages
from tests.fakes import FakeClient, FakeMessage


def _console() -> tuple[Console, StringIO]:
    buf = StringIO()
    return Console(file=buf, force_terminal=True, width=80, color_system=None), buf


def test_format_history_empty():
    assert format_history(default_messages()) == "(история пуста)"


def test_format_history_truncates():
    messages = [
        {"role": "system", "content": "s"},
        {"role": "user", "content": "u"},
        {"role": "assistant", "content": "a" * 300},
        {"role": "tool", "tool_call_id": "c1", "content": "{}"},
    ]
    text = format_history(messages, 10)
    assert "[user] u" in text
    assert "..." in text
    assert "[tool c1]" in text


def test_handle_help_and_tools():
    console, buf = _console()
    memory = MemoryStore.__new__(MemoryStore)
    assert handle_command("/help", memory=memory, console=console, stdin=StringIO()) == "continue"
    assert "/reset" in buf.getvalue()
    buf.truncate(0)
    buf.seek(0)
    assert handle_command("/tools", memory=memory, console=console, stdin=StringIO()) == "continue"
    assert "get_weather" in buf.getvalue()
    assert handle_command("/exit", memory=memory, console=console, stdin=StringIO()) == "exit"
    assert handle_command("hello", memory=memory, console=console, stdin=StringIO()) is None


def test_handle_history_and_reset(tmp_path, settings):
    memory = MemoryStore(settings)
    memory.save(
        [
            {"role": "system", "content": "s"},
            {"role": "user", "content": "hi"},
            {"role": "assistant", "content": "yo"},
        ]
    )
    console, buf = _console()
    handle_command("/history 1", memory=memory, console=console, stdin=StringIO())
    assert "[assistant] yo" in buf.getvalue()
    console, buf = _console()
    handle_command("/reset", memory=memory, console=console, stdin=StringIO("y\n"))
    assert "очищена" in buf.getvalue().lower()
    assert len(memory.load()) == 1
    handle_command("/reset", memory=memory, console=console, stdin=StringIO("n\n"))


def test_oneshot_prints_markdown(settings):
    memory = MemoryStore(settings)
    agent = Agent(settings, memory, FakeClient([FakeMessage(content="**ok**")]))
    console, buf = _console()
    code = run_oneshot(agent, "привет", console)
    assert code == 0
    assert "ok" in buf.getvalue()
    assert memory.load()[-1]["content"] == "**ok**"


def test_repl_exit_and_question(settings):
    memory = MemoryStore(settings)
    agent = Agent(settings, memory, FakeClient([FakeMessage(content="ответ")]))
    console, buf = _console()
    lines = iter(["  ", "/help", "вопрос", "/exit"])
    code = run_repl(
        agent,
        memory,
        console=console,
        stdin=StringIO(),
        input_fn=lambda _p: next(lines),
    )
    assert code == 0
    assert "ответ" in buf.getvalue()
    assert "/help" in buf.getvalue() or "Команды" in buf.getvalue()


def test_repl_keyboard_interrupt_then_eof(settings):
    memory = MemoryStore(settings)
    agent = Agent(settings, memory, FakeClient([]))
    console, _buf = _console()
    state = {"n": 0}

    def _input(_p: str) -> str:
        state["n"] += 1
        if state["n"] == 1:
            raise KeyboardInterrupt
        raise EOFError

    assert run_repl(agent, memory, console=console, input_fn=_input) == 0


def test_handle_unknown_and_bad_history_n(settings):
    memory = MemoryStore(settings)
    console, buf = _console()
    handle_command("/nope", memory=memory, console=console, stdin=StringIO())
    assert "Неизвестная команда" in buf.getvalue()
    console, buf = _console()
    handle_command("/history zz", memory=memory, console=console, stdin=StringIO())
    assert "числом" in buf.getvalue()


def test_oneshot_llm_error(settings):
    from agent.llm import LLMAuthError

    memory = MemoryStore(settings)
    agent = Agent(settings, memory, FakeClient([]))

    def _fail(*_a, **_k):
        raise LLMAuthError("bad key")

    agent.run = _fail  # type: ignore[method-assign]
    console, buf = _console()
    assert run_oneshot(agent, "q", console) == 1
    assert "bad key" in buf.getvalue()


def test_main_oneshot(monkeypatch, settings):
    memory = MemoryStore(settings)
    agent = Agent(settings, memory, FakeClient([FakeMessage(content="hi")]))
    monkeypatch.setattr("agent.cli.load_settings", lambda: settings)
    monkeypatch.setattr("agent.cli.build_agent", lambda _s: (agent, memory))
    assert main(["привет"]) == 0


def test_main_missing_key(monkeypatch):
    def _boom() -> None:
        raise ConfigError("Не задан OPENAI_API_KEY")

    monkeypatch.setattr("agent.cli.load_settings", _boom)
    assert main([]) == 1
