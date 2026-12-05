"""Обработчики команд и сообщений Telegram-бота."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from aiogram import F, Router
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandObject
from aiogram.types import (
    CallbackQuery,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from aiogram.utils.chat_action import ChatActionSender

from agent.llm import LLMAuthError, LLMError
from agent.memory import format_history
from agent.tools import TOOL_SCHEMAS, configure, files
from bot.formatting import escape_html, md_to_telegram_html, split_message
from bot.session import ChatSession, SessionRegistry

logger = logging.getLogger(__name__)

BUSY_TEXT = "⏳ Думаю над предыдущим сообщением…"
NON_TEXT_HINT = "Пока понимаю только текст 🙂"
AUTH_ERROR_TEXT = "Проблема с ключом LLM, проверь настройки."
LLM_ERROR_TEXT = "LLM сейчас недоступна, попробуй позже."
GENERIC_ERROR_TEXT = "Что-то пошло не так, попробуй ещё раз."
RESET_DONE = "История очищена."
RESET_CANCELLED = "Отменено."
CHUNK_PAUSE = 0.5

START_TEXT = (
    "Привет! Я AI-агент в Telegram.\n\n"
    "Умею искать в интернете, смотреть погоду и курсы, работать с файлами в "
    "песочнице чата и генерировать QR-коды.\n\n"
    "Команды: /help /tools /history /files /reset"
)

HELP_TEXT = (
    "/start — приветствие\n"
    "/help — эта справка\n"
    "/tools — список инструментов\n"
    "/history [n] — последние сообщения\n"
    "/files — файлы песочницы чата\n"
    "/reset — очистить историю\n\n"
    "Примеры:\n"
    "• Какая погода в Казани?\n"
    "• Сколько стоят BTC и ETH?\n"
    "• Сделай QR для https://example.com"
)


def _tool_lines() -> str:
    lines: list[str] = []
    for schema in TOOL_SCHEMAS:
        fn = schema.get("function") or {}
        lines.append(f"• {fn.get('name', '?')}: {fn.get('description', '')}")
    return "\n".join(lines)


def reset_keyboard() -> InlineKeyboardMarkup:
    """Клавиатура подтверждения /reset."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Да, очистить", callback_data="reset:yes"),
                InlineKeyboardButton(text="Отмена", callback_data="reset:no"),
            ]
        ]
    )


async def send_chunks(message: Message, chunks: list[str]) -> None:
    """Отправить готовые HTML-куски, с паузой 0.5 и fallback без parse_mode."""
    for index, chunk in enumerate(chunks):
        if index:
            await asyncio.sleep(CHUNK_PAUSE)
        try:
            await message.answer(chunk, parse_mode=ParseMode.HTML)
        except TelegramBadRequest:
            logger.warning("TelegramBadRequest, повтор без parse_mode")
            await message.answer(chunk)


def qr_file_path(session: ChatSession, raw_path: str) -> Path:
    """Путь к PNG QR относительно песочницы чата."""
    raw = Path(raw_path)
    rel = Path(*raw.parts[1:]) if len(raw.parts) > 1 else raw
    return session.workspace_dir / rel


def run_agent_sync(session: ChatSession, user_text: str) -> tuple[str, list[Path]]:
    """Синхронный прогон агента (для asyncio.to_thread)."""
    configure(str(session.workspace_dir))
    photos: list[Path] = []

    def on_tool_result(name: str, result: dict) -> None:
        if name != "generate_qr" or "path" not in result:
            return
        photos.append(qr_file_path(session, str(result["path"])))

    answer = session.agent.run(user_text, on_tool_result=on_tool_result)
    return answer, photos


async def send_qr_photos(message: Message, paths: list[Path]) -> None:
    """Отправить QR PNG картинкой или текстом, если файла нет."""
    bot = message.bot
    chat_id = message.chat.id
    for path in paths:
        if bot is None:
            break
        if path.is_file():
            await bot.send_photo(chat_id, FSInputFile(path))
            continue
        logger.warning("QR-файл не найден: %s", path)
        await message.answer(f"QR сохранён как {path.as_posix()}, но файл не удалось открыть.")


class BotHandlers:
    """Обработчики с доступом к SessionRegistry."""

    def __init__(self, registry: SessionRegistry) -> None:
        self.registry = registry

    async def cmd_start(self, message: Message) -> None:
        await message.answer(START_TEXT)

    async def cmd_help(self, message: Message) -> None:
        await message.answer(HELP_TEXT)

    async def cmd_tools(self, message: Message) -> None:
        await message.answer(_tool_lines())

    async def cmd_reset(self, message: Message) -> None:
        await message.answer("Очистить историю диалога?", reply_markup=reset_keyboard())

    async def cb_reset_yes(self, callback: CallbackQuery) -> None:
        await callback.answer()
        chat = callback.message.chat if callback.message else None
        if chat is None:
            return
        self.registry.get(chat.id).memory.reset()
        if callback.message:
            await callback.message.edit_text(RESET_DONE)

    async def cb_reset_no(self, callback: CallbackQuery) -> None:
        await callback.answer()
        if callback.message:
            await callback.message.edit_text(RESET_CANCELLED)

    async def cmd_history(self, message: Message, command: CommandObject | None = None) -> None:
        n = 10
        args = command.args if command is not None else None
        if args:
            try:
                n = max(1, int(args.strip()))
            except ValueError:
                await message.answer("n должен быть числом")
                return
        session = self.registry.get(message.chat.id)
        text = format_history(session.memory.load(), n)
        await send_chunks(message, split_message(escape_html(text)))

    async def cmd_files(self, message: Message) -> None:
        session = self.registry.get(message.chat.id)

        def _list() -> dict:
            configure(str(session.workspace_dir))
            return files.list_files()

        listed = await asyncio.to_thread(_list)
        items = listed.get("files") or []
        if not items:
            await message.answer("Песочница пуста.")
            return
        lines = [f"{item['path']} — {item['size']} байт" for item in items]
        await send_chunks(message, split_message(escape_html("\n".join(lines))))

    async def on_text(self, message: Message) -> None:
        chat_id = message.chat.id
        if self.registry.is_busy(chat_id):
            await message.answer(BUSY_TEXT)
            return
        session = self.registry.get(chat_id)
        if session.lock.locked():
            await message.answer(BUSY_TEXT)
            return
        user_text = message.text or ""
        bot = message.bot
        async with session.lock, self.registry.semaphore:
            try:
                if bot is not None:
                    typing_cm = ChatActionSender.typing(chat_id=chat_id, bot=bot)
                else:
                    typing_cm = _NullCM()
                async with typing_cm:
                    answer, photos = await asyncio.to_thread(run_agent_sync, session, user_text)
            except LLMAuthError:
                await message.answer(AUTH_ERROR_TEXT)
                return
            except LLMError:
                await message.answer(LLM_ERROR_TEXT)
                return
            except Exception:
                logger.exception("Ошибка прогона агента")
                await message.answer(GENERIC_ERROR_TEXT)
                return
        if answer:
            chunks = [md_to_telegram_html(c) for c in split_message(answer)]
            await send_chunks(message, chunks)
        await send_qr_photos(message, photos)

    async def on_non_text(self, message: Message) -> None:
        await message.answer(NON_TEXT_HINT)


def build_router(registry: SessionRegistry) -> Router:
    """Собрать роутер команд и сообщений."""
    handlers = BotHandlers(registry)
    router = Router(name="agent-bot")
    router.message.register(handlers.cmd_start, Command("start"))
    router.message.register(handlers.cmd_help, Command("help"))
    router.message.register(handlers.cmd_tools, Command("tools"))
    router.message.register(handlers.cmd_reset, Command("reset"))
    router.message.register(handlers.cmd_history, Command("history"))
    router.message.register(handlers.cmd_files, Command("files"))
    router.callback_query.register(handlers.cb_reset_yes, F.data == "reset:yes")
    router.callback_query.register(handlers.cb_reset_no, F.data == "reset:no")
    router.message.register(handlers.on_text, F.text)
    router.message.register(handlers.on_non_text)
    return router


class _NullCM:
    async def __aenter__(self) -> _NullCM:
        return self

    async def __aexit__(self, *args: object) -> None:
        return None
