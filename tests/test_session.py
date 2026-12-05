"""Тесты SessionRegistry: изоляция чатов и lock."""

from __future__ import annotations

import asyncio
from dataclasses import replace

from bot.session import SessionRegistry
from tests.fakes import FakeClient


def _bot_settings(settings, tmp_path):
    return replace(
        settings,
        memory_dir=str(tmp_path / "mem"),
        workspace_root=str(tmp_path / "ws"),
    )


def test_paths_isolated_by_chat_id(settings, tmp_path):
    settings = _bot_settings(settings, tmp_path)

    async def _run() -> None:
        registry = SessionRegistry(settings, FakeClient([]), asyncio.Semaphore(4))
        a = registry.get(111)
        b = registry.get(222)
        assert a is registry.get(111)
        assert a is not b
        assert a.agent.settings.memory_path.endswith("111.json")
        assert b.agent.settings.memory_path.endswith("222.json")
        assert a.workspace_dir != b.workspace_dir
        assert a.workspace_dir.name == "111"
        assert b.workspace_dir.name == "222"

    asyncio.run(_run())


def test_lock_serializes_same_chat(settings, tmp_path):
    settings = _bot_settings(settings, tmp_path)

    async def _run() -> None:
        registry = SessionRegistry(settings, FakeClient([]), asyncio.Semaphore(4))
        session = registry.get(1)
        order: list[str] = []

        async def job(tag: str) -> None:
            async with session.lock:
                order.append(f"start-{tag}")
                await asyncio.sleep(0.02)
                order.append(f"end-{tag}")

        await asyncio.gather(job("a"), job("b"))
        assert order in (
            ["start-a", "end-a", "start-b", "end-b"],
            ["start-b", "end-b", "start-a", "end-a"],
        )

    asyncio.run(_run())


def test_different_chats_run_in_parallel(settings, tmp_path):
    settings = _bot_settings(settings, tmp_path)

    async def _run() -> None:
        registry = SessionRegistry(settings, FakeClient([]), asyncio.Semaphore(4))
        overlap = asyncio.Event()
        inside = 0

        async def job(chat_id: int) -> None:
            nonlocal inside
            session = registry.get(chat_id)
            async with session.lock:
                inside += 1
                if inside == 2:
                    overlap.set()
                await asyncio.sleep(0.05)
                inside -= 1

        await asyncio.gather(job(1), job(2))
        assert overlap.is_set()

    asyncio.run(_run())


def test_is_busy_when_lock_held(settings, tmp_path):
    settings = _bot_settings(settings, tmp_path)

    async def _run() -> None:
        registry = SessionRegistry(settings, FakeClient([]), asyncio.Semaphore(2))
        session = registry.get(7)
        assert registry.is_busy(7) is False
        await session.lock.acquire()
        try:
            assert registry.is_busy(7) is True
            assert registry.is_busy(8) is False
        finally:
            session.lock.release()

    asyncio.run(_run())
