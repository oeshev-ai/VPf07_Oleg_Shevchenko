"""Общие фикстуры тестов."""

from __future__ import annotations

from pathlib import Path

import pytest

from agent.config import Settings
from agent.tools import configure


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    ws = tmp_path / "workspace"
    ws.mkdir()
    configure(str(ws))
    return Settings(
        openai_api_key="sk-test",
        openai_base_url="https://example.test/v1",
        model_name="test-model",
        memory_path=str(tmp_path / "memory.json"),
        workspace_dir=str(ws),
        max_tool_iterations=8,
        context_max_messages=40,
        log_level="INFO",
    )
