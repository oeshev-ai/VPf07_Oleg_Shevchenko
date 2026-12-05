"""Генерация QR-кодов в песочнице workspace."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import qrcode

from agent.tools.files import resolve_sandbox_path

SCHEMA = {
    "type": "function",
    "function": {
        "name": "generate_qr",
        "description": "Сгенерировать QR-код (PNG) и сохранить в песочницу workspace.",
        "parameters": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Данные для кодирования"},
                "filename": {
                    "type": "string",
                    "default": "qr.png",
                    "description": "Имя PNG-файла внутри workspace",
                },
            },
            "required": ["text"],
            "additionalProperties": False,
        },
    },
}


def generate_qr(text: str, filename: str = "qr.png") -> dict[str, Any]:
    """Сохранить QR PNG в песочницу. Расширение .png принудительно."""
    name = filename or "qr.png"
    stem = Path(name).stem or "qr"
    parent = str(Path(name).parent) if Path(name).parent.as_posix() not in {".", ""} else ""
    rel = f"{parent}/{stem}.png" if parent else f"{stem}.png"
    resolved = resolve_sandbox_path(rel)
    if isinstance(resolved, dict):
        return resolved
    resolved.parent.mkdir(parents=True, exist_ok=True)
    img = qrcode.make(text)
    img.save(resolved)
    from agent.tools.files import get_workspace

    display = resolved.relative_to(get_workspace()).as_posix()
    workspace_name = get_workspace().name
    return {"path": f"{workspace_name}/{display}", "data": text}
