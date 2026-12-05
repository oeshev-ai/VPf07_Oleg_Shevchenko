"""Per-chat Agent, память и блокировки."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from agent.config import Settings
from agent.core import Agent
from agent.memory import MemoryStore


@dataclass
class ChatSession:
    """Состояние одного Telegram-чата."""

    agent: Agent
    memory: MemoryStore
    lock: asyncio.Lock
    workspace_dir: Path
    chat_id: int


class SessionRegistry:
    """Ленивый реестр сессий: отдельная память и песочница на chat_id."""

    def __init__(
        self,
        settings: Settings,
        client: Any,
        semaphore: asyncio.Semaphore,
    ) -> None:
        self.settings = settings
        self.client = client
        self.semaphore = semaphore
        self._sessions: dict[int, ChatSession] = {}

    def get(self, chat_id: int) -> ChatSession:
        """Вернуть существующую сессию или создать новую."""
        session = self._sessions.get(chat_id)
        if session is not None:
            return session
        memory_dir = Path(self.settings.memory_dir)
        memory_dir.mkdir(parents=True, exist_ok=True)
        workspace_dir = Path(self.settings.workspace_root) / str(chat_id)
        workspace_dir.mkdir(parents=True, exist_ok=True)
        chat_settings = replace(
            self.settings,
            memory_path=str(memory_dir / f"{chat_id}.json"),
            workspace_dir=str(workspace_dir),
        )
        memory = MemoryStore(chat_settings)
        agent = Agent(chat_settings, memory, self.client)
        session = ChatSession(
            agent=agent,
            memory=memory,
            lock=asyncio.Lock(),
            workspace_dir=workspace_dir,
            chat_id=chat_id,
        )
        self._sessions[chat_id] = session
        return session

    def is_busy(self, chat_id: int) -> bool:
        """True, если в чате уже идёт прогон."""
        session = self._sessions.get(chat_id)
        return session is not None and session.lock.locked()
