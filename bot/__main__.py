"""Точка входа: python -m bot."""

from __future__ import annotations

import asyncio
import logging
import sys

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramUnauthorizedError
from aiogram.types import BotCommand

from agent.config import ConfigError, load_settings
from agent.llm import create_client
from bot.filters import PrivateChatFilter, WhitelistFilter
from bot.handlers import build_router
from bot.session import SessionRegistry

logger = logging.getLogger(__name__)

BOT_COMMANDS = [
    BotCommand(command="start", description="Приветствие и возможности"),
    BotCommand(command="help", description="Справка по командам"),
    BotCommand(command="tools", description="Список инструментов"),
    BotCommand(command="history", description="История диалога"),
    BotCommand(command="files", description="Файлы песочницы"),
    BotCommand(command="reset", description="Очистить историю"),
]


def require_bot_token(token: str) -> str:
    """BOT_TOKEN обязателен только для бота."""
    value = (token or "").strip()
    if not value:
        raise ConfigError("Не задан BOT_TOKEN. Добавьте токен @BotFather в .env")
    return value


async def run_bot() -> None:
    """Создать Bot/Dispatcher и начать long polling."""
    settings = load_settings()
    token = require_bot_token(settings.bot_token)
    client = create_client(settings)
    semaphore = asyncio.Semaphore(settings.max_concurrent_runs)
    registry = SessionRegistry(settings, client, semaphore)
    bot = Bot(token=token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    private = PrivateChatFilter()
    whitelist = WhitelistFilter(settings.allowed_user_ids)
    dp.message.filter(private, whitelist)
    dp.callback_query.filter(private, whitelist)
    dp.include_router(build_router(registry))
    await bot.set_my_commands(BOT_COMMANDS)
    logger.info("Бот запущен, long polling")
    await dp.start_polling(bot)


def main() -> int:
    """Синхронная обёртка точки входа."""
    try:
        asyncio.run(run_bot())
    except ConfigError as exc:
        print(exc, file=sys.stderr)
        return 1
    except TelegramUnauthorizedError:
        print(
            "Неверный BOT_TOKEN. Проверьте токен от @BotFather в .env",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
