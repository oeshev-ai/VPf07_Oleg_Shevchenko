"""Интерактивный REPL и one-shot режим CLI."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections.abc import Callable
from typing import Any, TextIO

from rich.console import Console
from rich.markdown import Markdown

from agent.config import ConfigError, Settings, load_settings
from agent.core import Agent
from agent.llm import LLMAuthError, LLMError, create_client
from agent.memory import MemoryStore
from agent.tools import TOOL_SCHEMAS

logger = logging.getLogger(__name__)

HELP_TEXT = """\
Команды:
  /help           — эта справка
  /tools          — список инструментов
  /history [n]    — последние n сообщений (по умолчанию 10)
  /reset          — очистить память диалога
  /exit           — сохранить память и выйти
Ctrl+C прерывает ввод, Ctrl+D или /exit завершает сессию.
"""


def _tool_lines() -> list[str]:
    lines: list[str] = []
    for schema in TOOL_SCHEMAS:
        fn = schema.get("function") or {}
        name = fn.get("name", "?")
        desc = fn.get("description", "")
        lines.append(f"- {name}: {desc}")
    return lines


def format_history(messages: list[dict[str, Any]], n: int = 10) -> str:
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


def _confirm_reset(console: Console, stdin: TextIO) -> bool:
    console.print("Очистить историю диалога? [y/N]", end=" ")
    try:
        answer = stdin.readline()
    except KeyboardInterrupt:
        console.print()
        return False
    if not answer:
        return False
    return answer.strip().lower() in {"y", "yes", "д", "да"}


def handle_command(
    line: str,
    *,
    memory: MemoryStore,
    console: Console,
    stdin: TextIO,
) -> str | None:
    """Обработать слэш-команду. Возврат 'exit' | 'continue' | None (не команда)."""
    if not line.startswith("/"):
        return None
    parts = line.split()
    cmd = parts[0].lower()
    if cmd in {"/exit", "/quit"}:
        return "exit"
    if cmd == "/help":
        console.print(HELP_TEXT)
        return "continue"
    if cmd == "/tools":
        console.print("\n".join(_tool_lines()))
        return "continue"
    if cmd == "/history":
        n = 10
        if len(parts) > 1:
            try:
                n = max(1, int(parts[1]))
            except ValueError:
                console.print("n должен быть числом", style="yellow")
                return "continue"
        console.print(format_history(memory.load(), n), markup=False)
        return "continue"
    if cmd == "/reset":
        if _confirm_reset(console, stdin):
            memory.reset()
            console.print("История очищена.")
        else:
            console.print("Отменено.")
        return "continue"
    console.print(f"Неизвестная команда: {cmd}. Введите /help.", style="yellow")
    return "continue"


def _on_tool_call(console: Console) -> Callable[[str, str], None]:
    def _hook(name: str, arguments: str) -> None:
        try:
            parsed = json.loads(arguments)
            shown = json.dumps(parsed, ensure_ascii=False)
        except json.JSONDecodeError:
            shown = arguments
        console.print(f"🔧 {name}({shown})", style="dim")

    return _hook


def run_oneshot(agent: Agent, question: str, console: Console | None = None) -> int:
    """Один прогон: ответ в stdout, память сохраняется."""
    console = console or Console()
    try:
        answer = agent.run(question, on_tool_call=_on_tool_call(console))
    except (LLMAuthError, LLMError) as exc:
        console.print(str(exc), style="red")
        return 1
    if answer:
        console.print(Markdown(answer))
    return 0


def run_repl(
    agent: Agent,
    memory: MemoryStore,
    *,
    console: Console | None = None,
    stdin: TextIO | None = None,
    input_fn: Callable[[str], str] | None = None,
) -> int:
    """Интерактивный цикл."""
    console = console or Console()
    stdin = stdin or sys.stdin

    def _read(prompt: str) -> str:
        if input_fn is not None:
            return input_fn(prompt)
        return console.input(prompt)

    console.print("AI-агент. /help — команды, /exit — выход.")
    while True:
        try:
            line = _read("you> ")
        except KeyboardInterrupt:
            console.print()
            continue
        except EOFError:
            console.print()
            break
        text = line.strip()
        if not text:
            continue
        action = handle_command(text, memory=memory, console=console, stdin=stdin)
        if action == "exit":
            break
        if action == "continue":
            continue
        try:
            answer = agent.run(text, on_tool_call=_on_tool_call(console))
        except KeyboardInterrupt:
            console.print("\nПрервано.", style="yellow")
            continue
        except (LLMAuthError, LLMError) as exc:
            console.print(str(exc), style="red")
            continue
        if answer:
            console.print(Markdown(answer))
    return 0


def build_agent(settings: Settings) -> tuple[Agent, MemoryStore]:
    """Собрать Agent + MemoryStore."""
    memory = MemoryStore(settings)
    client = create_client(settings)
    agent = Agent(settings, memory, client)
    return agent, memory


def main(argv: list[str] | None = None) -> int:
    """Точка входа CLI."""
    parser = argparse.ArgumentParser(prog="agent", add_help=True)
    parser.add_argument("question", nargs="*", help="Вопрос в one-shot режиме")
    args = parser.parse_args(argv)
    console = Console()
    try:
        settings = load_settings()
    except ConfigError as exc:
        console.print(str(exc), style="red")
        return 1
    try:
        agent, memory = build_agent(settings)
    except Exception as exc:  # noqa: BLE001
        console.print(f"Не удалось запустить агента: {exc}", style="red")
        return 1
    if args.question:
        return run_oneshot(agent, " ".join(args.question), console)
    return run_repl(agent, memory, console=console)


if __name__ == "__main__":
    raise SystemExit(main())
