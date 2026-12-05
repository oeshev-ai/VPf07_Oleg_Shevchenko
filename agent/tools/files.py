"""Файловые инструменты в песочнице workspace."""

from __future__ import annotations

from contextvars import ContextVar
from pathlib import Path
from typing import Any, Literal

MAX_WRITE_BYTES = 1_048_576
MAX_READ_BYTES = 256 * 1024

_workspace: ContextVar[Path | None] = ContextVar("workspace", default=None)

SCHEMA_READ = {
    "type": "function",
    "function": {
        "name": "read_file",
        "description": "Прочитать текстовый файл из песочницы workspace.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Относительный путь внутри workspace"},
            },
            "required": ["path"],
            "additionalProperties": False,
        },
    },
}

SCHEMA_WRITE = {
    "type": "function",
    "function": {
        "name": "write_file",
        "description": "Записать или дописать текстовый файл в песочнице workspace.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Относительный путь внутри workspace"},
                "content": {"type": "string", "description": "Содержимое для записи"},
                "mode": {
                    "type": "string",
                    "enum": ["w", "a"],
                    "default": "w",
                    "description": "w — перезаписать, a — дописать",
                },
            },
            "required": ["path", "content"],
            "additionalProperties": False,
        },
    },
}

SCHEMA_LIST = {
    "type": "function",
    "function": {
        "name": "list_files",
        "description": "Список файлов в песочнице workspace с размерами.",
        "parameters": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
}


def set_workspace(path: str | Path) -> None:
    """Задать корень песочницы для текущего контекста."""
    resolved = Path(path).resolve()
    resolved.mkdir(parents=True, exist_ok=True)
    _workspace.set(resolved)


def get_workspace() -> Path:
    """Корень песочницы текущего контекста."""
    value = _workspace.get()
    if value is None:
        raise RuntimeError("workspace не сконфигурирован")
    return value


def resolve_sandbox_path(path: str) -> Path | dict[str, str]:
    """Разрешить путь внутри песочницы или вернуть error-dict."""
    if not path or path.startswith(("/", "\\")) or Path(path).is_absolute():
        return {"error": "доступ запрещён"}
    base = get_workspace()
    candidate = (base / path).resolve()
    if not candidate.is_relative_to(base):
        return {"error": "доступ запрещён"}
    return candidate


def _rel_display(resolved: Path) -> str:
    return resolved.relative_to(get_workspace()).as_posix()


def read_file(path: str) -> dict[str, Any]:
    """Прочитать файл (лимит 256 КБ)."""
    resolved = resolve_sandbox_path(path)
    if isinstance(resolved, dict):
        return resolved
    if not resolved.is_file():
        return {"error": f"файл не найден: {_rel_display(resolved)}"}
    with resolved.open("rb") as fh:
        data = fh.read(MAX_READ_BYTES + 1)
    truncated = len(data) > MAX_READ_BYTES
    text = data[:MAX_READ_BYTES].decode("utf-8", errors="replace")
    result: dict[str, Any] = {"path": _rel_display(resolved), "content": text}
    if truncated:
        result["truncated"] = True
    return result


def write_file(path: str, content: str, mode: Literal["w", "a"] = "w") -> dict[str, Any]:
    """Записать файл (лимит 1 МБ)."""
    if mode not in {"w", "a"}:
        return {"error": f"неподдерживаемый mode: {mode}"}
    payload = content.encode("utf-8")
    if len(payload) > MAX_WRITE_BYTES:
        return {"error": "превышен лимит содержимого 1 МБ"}
    resolved = resolve_sandbox_path(path)
    if isinstance(resolved, dict):
        return resolved
    existing = resolved.stat().st_size if mode == "a" and resolved.exists() else 0
    if existing + len(payload) > MAX_WRITE_BYTES:
        return {"error": "превышен лимит содержимого 1 МБ"}
    resolved.parent.mkdir(parents=True, exist_ok=True)
    if mode == "a":
        with resolved.open("a", encoding="utf-8") as fh:
            fh.write(content)
    else:
        resolved.write_text(content, encoding="utf-8")
    return {"path": _rel_display(resolved), "bytes_written": len(payload)}


def list_files() -> dict[str, Any]:
    """Список относительных путей и размеров."""
    base = get_workspace()
    items: list[dict[str, Any]] = []
    for p in sorted(base.rglob("*")):
        if p.is_file():
            items.append(
                {
                    "path": p.relative_to(base).as_posix(),
                    "size": p.stat().st_size,
                }
            )
    return {"files": items}
