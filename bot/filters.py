"""Фильтры: только приватные чаты и опциональный whitelist."""

from __future__ import annotations

import logging

from aiogram.filters import BaseFilter
from aiogram.types import CallbackQuery, Message, TelegramObject

logger = logging.getLogger(__name__)


class PrivateChatFilter(BaseFilter):
    """Пропускает только private-чаты."""

    async def __call__(self, event: Message | CallbackQuery) -> bool:
        chat = getattr(event, "chat", None)
        if chat is None:
            message = getattr(event, "message", None)
            chat = getattr(message, "chat", None) if message is not None else None
        return bool(chat) and str(getattr(chat, "type", "")) == "private"


class WhitelistFilter(BaseFilter):
    """Пустой список — все; иначе только перечисленные user id. Иначе молча drop + log."""

    def __init__(self, allowed: frozenset[int]) -> None:
        self.allowed = allowed

    async def __call__(self, event: TelegramObject) -> bool:
        if not self.allowed:
            return True
        user = getattr(event, "from_user", None)
        user_id = getattr(user, "id", None)
        if user_id in self.allowed:
            return True
        logger.info("Игнор пользователя вне whitelist: %s", user_id)
        return False
