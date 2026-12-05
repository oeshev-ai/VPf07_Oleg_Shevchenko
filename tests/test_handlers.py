"""Тесты Telegram-хендлеров на AsyncMock, без сети."""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram.exceptions import TelegramBadRequest, TelegramUnauthorizedError
from aiogram.filters import CommandObject
from aiogram.types import Message

from agent.llm import LLMAuthError, LLMError
from bot.filters import PrivateChatFilter, WhitelistFilter
from bot.handlers import (
    AUTH_ERROR_TEXT,
    BUSY_TEXT,
    GENERIC_ERROR_TEXT,
    HELP_TEXT,
    LLM_ERROR_TEXT,
    NON_TEXT_HINT,
    RESET_CANCELLED,
    RESET_DONE,
    START_TEXT,
    BotHandlers,
    send_chunks,
)
from bot.session import SessionRegistry
from tests.fakes import FakeClient, FakeMessage, FakeToolCall


def _settings(settings, tmp_path):
    return replace(
        settings,
        memory_dir=str(tmp_path / "mem"),
        workspace_root=str(tmp_path / "ws"),
    )


def _message(*, text="/start", chat_id=1, bot=None) -> MagicMock:
    msg = MagicMock(spec=Message)
    msg.text = text
    msg.chat = MagicMock()
    msg.chat.id = chat_id
    msg.chat.type = "private"
    msg.from_user = MagicMock()
    msg.from_user.id = 10
    msg.answer = AsyncMock()
    msg.bot = bot
    return msg


def _handlers(settings, tmp_path, client=None) -> tuple[BotHandlers, SessionRegistry]:
    registry = SessionRegistry(
        _settings(settings, tmp_path),
        client or FakeClient([]),
        asyncio.Semaphore(4),
    )
    return BotHandlers(registry), registry


def test_cmd_start(settings, tmp_path):
    h, _ = _handlers(settings, tmp_path)
    msg = _message()

    async def _run() -> None:
        await h.cmd_start(msg)

    asyncio.run(_run())
    msg.answer.assert_awaited()
    assert START_TEXT in msg.answer.await_args.args[0]


def test_cmd_help_and_tools(settings, tmp_path):
    h, _ = _handlers(settings, tmp_path)
    msg = _message()

    async def _run() -> None:
        await h.cmd_help(msg)
        await h.cmd_tools(msg)

    asyncio.run(_run())
    texts = [c.args[0] for c in msg.answer.await_args_list]
    assert HELP_TEXT in texts
    assert any("get_weather" in t for t in texts)


def test_reset_keyboard_yes_clears(settings, tmp_path):
    h, registry = _handlers(settings, tmp_path)
    session = registry.get(1)
    session.memory.save(
        [
            {"role": "system", "content": "s"},
            {"role": "user", "content": "hi"},
            {"role": "assistant", "content": "yo"},
        ]
    )
    cb = MagicMock()
    cb.answer = AsyncMock()
    cb.message = MagicMock()
    cb.message.chat = MagicMock()
    cb.message.chat.id = 1
    cb.message.edit_text = AsyncMock()

    async def _run() -> None:
        await h.cb_reset_yes(cb)

    asyncio.run(_run())
    cb.answer.assert_awaited()
    cb.message.edit_text.assert_awaited_with(RESET_DONE)
    assert len(session.memory.load()) == 1


def test_reset_no_keeps_history(settings, tmp_path):
    h, registry = _handlers(settings, tmp_path)
    session = registry.get(1)
    session.memory.save(
        [
            {"role": "system", "content": "s"},
            {"role": "user", "content": "hi"},
            {"role": "assistant", "content": "yo"},
        ]
    )
    cb = MagicMock()
    cb.answer = AsyncMock()
    cb.message = MagicMock()
    cb.message.edit_text = AsyncMock()

    async def _run() -> None:
        await h.cb_reset_no(cb)

    asyncio.run(_run())
    cb.message.edit_text.assert_awaited_with(RESET_CANCELLED)
    assert any(m.get("content") == "hi" for m in session.memory.load())


def test_history_command(settings, tmp_path):
    h, registry = _handlers(settings, tmp_path)
    registry.get(1).memory.save(
        [
            {"role": "system", "content": "s"},
            {"role": "user", "content": "hello"},
            {"role": "assistant", "content": "world"},
        ]
    )
    msg = _message(chat_id=1)

    async def _run() -> None:
        await h.cmd_history(msg, CommandObject(prefix="/", command="history", args="2"))

    asyncio.run(_run())
    sent = msg.answer.await_args.args[0]
    assert "hello" in sent
    assert "world" in sent


def test_text_sends_answer(settings, tmp_path, monkeypatch):
    monkeypatch.setattr("bot.handlers.asyncio.sleep", AsyncMock())
    monkeypatch.setattr(
        "bot.handlers.ChatActionSender.typing",
        lambda **k: _null_cm(),
    )
    client = FakeClient([FakeMessage(content="привет")])
    h, _ = _handlers(settings, tmp_path, client)
    msg = _message(text="hi", chat_id=5, bot=MagicMock())

    async def _run() -> None:
        await h.on_text(msg)

    asyncio.run(_run())
    msg.answer.assert_awaited()
    assert "привет" in msg.answer.await_args.args[0]


def test_long_answer_multiple_sends(settings, tmp_path, monkeypatch):
    monkeypatch.setattr("bot.handlers.asyncio.sleep", AsyncMock())
    monkeypatch.setattr("bot.handlers.ChatActionSender.typing", lambda **k: _null_cm())
    long_text = "абзац\n\n" * 800
    client = FakeClient([FakeMessage(content=long_text)])
    h, _ = _handlers(settings, tmp_path, client)
    msg = _message(text="long", bot=MagicMock())

    async def _run() -> None:
        await h.on_text(msg)

    asyncio.run(_run())
    assert msg.answer.await_count > 1


def test_qr_sends_photo(settings, tmp_path, monkeypatch):
    monkeypatch.setattr("bot.handlers.asyncio.sleep", AsyncMock())
    monkeypatch.setattr("bot.handlers.ChatActionSender.typing", lambda **k: _null_cm())
    client = FakeClient(
        [
            FakeMessage(
                tool_calls=[
                    FakeToolCall(
                        "c1",
                        "generate_qr",
                        json.dumps({"text": "https://example.com", "filename": "qr.png"}),
                    )
                ]
            ),
            FakeMessage(content="QR готов"),
        ]
    )
    h, _ = _handlers(settings, tmp_path, client)
    bot = MagicMock()
    bot.send_photo = AsyncMock()
    msg = _message(text="qr", chat_id=9, bot=bot)

    async def _run() -> None:
        await h.on_text(msg)

    asyncio.run(_run())
    bot.send_photo.assert_awaited()


def test_llm_error_friendly(settings, tmp_path, monkeypatch):
    monkeypatch.setattr("bot.handlers.ChatActionSender.typing", lambda **k: _null_cm())
    h, registry = _handlers(settings, tmp_path, FakeClient([]))
    registry.get(1).agent.run = MagicMock(side_effect=LLMError("down"))  # type: ignore[method-assign]
    msg = _message(text="hi", chat_id=1, bot=MagicMock())

    async def _run() -> None:
        await h.on_text(msg)

    asyncio.run(_run())
    assert msg.answer.await_args.args[0] == LLM_ERROR_TEXT


def test_generic_error(settings, tmp_path, monkeypatch):
    monkeypatch.setattr("bot.handlers.ChatActionSender.typing", lambda **k: _null_cm())
    h, registry = _handlers(settings, tmp_path, FakeClient([]))
    registry.get(1).agent.run = MagicMock(side_effect=RuntimeError("boom"))  # type: ignore[method-assign]
    msg = _message(text="hi", chat_id=1, bot=MagicMock())

    async def _run() -> None:
        await h.on_text(msg)

    asyncio.run(_run())
    assert msg.answer.await_args.args[0] == GENERIC_ERROR_TEXT
    assert AUTH_ERROR_TEXT != GENERIC_ERROR_TEXT


def test_non_text_hint(settings, tmp_path):
    h, _ = _handlers(settings, tmp_path)
    msg = _message(text=None)

    async def _run() -> None:
        await h.on_non_text(msg)

    asyncio.run(_run())
    assert msg.answer.await_args.args[0] == NON_TEXT_HINT


def test_busy_lock(settings, tmp_path):
    h, registry = _handlers(settings, tmp_path)
    session = registry.get(3)

    async def _run() -> None:
        await session.lock.acquire()
        try:
            msg = _message(text="hi", chat_id=3)
            await h.on_text(msg)
            assert msg.answer.await_args.args[0] == BUSY_TEXT
        finally:
            session.lock.release()

    asyncio.run(_run())


def test_telegram_bad_request_fallback(monkeypatch):
    monkeypatch.setattr("bot.handlers.asyncio.sleep", AsyncMock())
    msg = _message()
    err = TelegramBadRequest(method=MagicMock(), message="can't parse entities")
    msg.answer = AsyncMock(side_effect=[err, None])

    async def _run() -> None:
        await send_chunks(msg, ["hello"])

    asyncio.run(_run())
    assert msg.answer.await_count == 2
    assert msg.answer.await_args_list[1].kwargs.get("parse_mode") is None


def test_private_and_whitelist_filters():
    private = PrivateChatFilter()
    allow = WhitelistFilter(frozenset({10}))
    deny_all = WhitelistFilter(frozenset({99}))
    open_all = WhitelistFilter(frozenset())

    msg_ok = _message()
    msg_ok.from_user.id = 10
    group = _message()
    group.chat.type = "group"

    async def _run() -> None:
        assert await private(msg_ok) is True
        assert await private(group) is False
        assert await open_all(msg_ok) is True
        assert await allow(msg_ok) is True
        assert await deny_all(msg_ok) is False

    asyncio.run(_run())


def _null_cm():
    class CM:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

    return CM()


def test_cmd_reset_shows_keyboard(settings, tmp_path):
    h, _ = _handlers(settings, tmp_path)
    msg = _message()

    async def _run() -> None:
        await h.cmd_reset(msg)

    asyncio.run(_run())
    assert "Очистить" in msg.answer.await_args.args[0]
    assert msg.answer.await_args.kwargs.get("reply_markup") is not None


def test_history_bad_n(settings, tmp_path):
    h, _ = _handlers(settings, tmp_path)
    msg = _message()

    async def _run() -> None:
        await h.cmd_history(msg, CommandObject(prefix="/", command="history", args="zz"))

    asyncio.run(_run())
    assert "числом" in msg.answer.await_args.args[0]


def test_cmd_files_empty_and_listed(settings, tmp_path):
    h, registry = _handlers(settings, tmp_path)
    msg = _message(chat_id=4)

    async def _run() -> None:
        await h.cmd_files(msg)
        session = registry.get(4)
        from agent.tools import configure, files

        configure(str(session.workspace_dir))
        files.write_file("n.txt", "hi")
        await h.cmd_files(msg)

    asyncio.run(_run())
    texts = [c.args[0] for c in msg.answer.await_args_list]
    assert any("пуста" in t for t in texts)
    assert any("n.txt" in t for t in texts)


def test_llm_auth_error(settings, tmp_path, monkeypatch):
    monkeypatch.setattr("bot.handlers.ChatActionSender.typing", lambda **k: _null_cm())
    h, registry = _handlers(settings, tmp_path, FakeClient([]))
    registry.get(1).agent.run = MagicMock(side_effect=LLMAuthError("nope"))
    msg = _message(text="hi", chat_id=1, bot=MagicMock())

    async def _run() -> None:
        await h.on_text(msg)

    asyncio.run(_run())
    assert msg.answer.await_args.args[0] == AUTH_ERROR_TEXT


def test_qr_missing_file_message(settings, tmp_path, monkeypatch):
    monkeypatch.setattr("bot.handlers.asyncio.sleep", AsyncMock())
    monkeypatch.setattr("bot.handlers.ChatActionSender.typing", lambda **k: _null_cm())
    h, _registry = _handlers(settings, tmp_path, FakeClient([FakeMessage(content="ok")]))

    def _fake_run(sess, text):
        from pathlib import Path

        return "ok", [Path(sess.workspace_dir) / "missing.png"]

    monkeypatch.setattr("bot.handlers.run_agent_sync", _fake_run)
    bot = MagicMock()
    bot.send_photo = AsyncMock()
    msg = _message(text="qr", chat_id=2, bot=bot)

    async def _run() -> None:
        await h.on_text(msg)

    asyncio.run(_run())
    bot.send_photo.assert_not_awaited()
    assert any("не удалось открыть" in c.args[0] for c in msg.answer.await_args_list)


def test_build_router(settings, tmp_path):
    from bot.handlers import build_router

    h, registry = _handlers(settings, tmp_path)
    router = build_router(registry)
    assert router.name == "agent-bot"


def test_require_bot_token():
    from agent.config import ConfigError
    from bot.__main__ import require_bot_token

    with pytest.raises(ConfigError, match="BOT_TOKEN"):
        require_bot_token("")
    assert require_bot_token("123:abc") == "123:abc"


def test_main_unauthorized_token(monkeypatch, capsys):
    from bot.__main__ import main

    def fake_run(coro):
        coro.close()
        raise TelegramUnauthorizedError(method=MagicMock(), message="Unauthorized")

    monkeypatch.setattr("bot.__main__.asyncio.run", fake_run)
    assert main() == 1
    assert "BOT_TOKEN" in capsys.readouterr().err
