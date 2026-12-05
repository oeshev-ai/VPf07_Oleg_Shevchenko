"""Markdown → HTML Telegram и разбиение длинных сообщений."""

from __future__ import annotations

import html

from markdown_it import MarkdownIt
from markdown_it.token import Token

TELEGRAM_LIMIT = 4000
_ALLOWED_HREF = ("http://", "https://", "tg://")
_FENCE_CLOSE = "\n```"
_FENCE_OPEN = "```\n"


def escape_html(text: str) -> str:
    """Экранировать &, <, >."""
    return html.escape(text, quote=False)


def md_to_telegram_html(text: str) -> str:
    """Сконвертировать Markdown в HTML-подмножество Telegram."""
    if not text:
        return ""
    chunks: list[str] = []
    md_buf: list[str] = []

    def flush_md() -> None:
        if not md_buf:
            return
        rendered = _render_markdown("\n".join(md_buf))
        if rendered:
            chunks.append(rendered)
        md_buf.clear()

    lines = text.split("\n")
    i = 0
    in_fence = False
    while i < len(lines):
        if _is_fence_marker(lines[i]):
            in_fence = not in_fence
            md_buf.append(lines[i])
            i += 1
            continue
        if not in_fence and "|" in lines[i]:
            flush_md()
            table: list[str] = []
            while i < len(lines) and "|" in lines[i] and not _is_fence_marker(lines[i]):
                table.append(lines[i])
                i += 1
            chunks.append("<pre>" + escape_html("\n".join(table)) + "</pre>")
            continue
        md_buf.append(lines[i])
        i += 1
    flush_md()
    return "\n".join(chunks).strip()


def _is_fence_marker(line: str) -> bool:
    stripped = line.lstrip()
    return stripped.startswith("```")


def _render_markdown(text: str) -> str:
    md = MarkdownIt("commonmark", {"html": False}).enable("strikethrough")
    return _render_block(md.parse(text)).strip()


def _render_block(tokens: list[Token]) -> str:
    out: list[str] = []
    i = 0
    while i < len(tokens):
        token = tokens[i]
        t = token.type
        if t == "inline":
            out.append(_render_inline(token.children or []))
        elif t == "heading_open":
            inner, i = _collect_until(tokens, i + 1, "heading_close")
            out.append("<b>" + inner + "</b>\n")
            continue
        elif t in {"fence", "code_block"}:
            body = token.content.rstrip("\n")
            out.append("<pre>" + escape_html(body) + "</pre>\n")
        elif t == "list_item_open":
            out.append("• ")
        elif t in {"list_item_close", "paragraph_close"}:
            if not out or not out[-1].endswith("\n"):
                out.append("\n")
        elif t == "hr":
            out.append("\n")
        i += 1
    return "".join(out)


def _collect_until(tokens: list[Token], start: int, close_type: str) -> tuple[str, int]:
    parts: list[str] = []
    i = start
    while i < len(tokens) and tokens[i].type != close_type:
        token = tokens[i]
        if token.type == "inline":
            parts.append(_render_inline(token.children or []))
        i += 1
    return "".join(parts), i


def _render_inline(children: list[Token]) -> str:
    out: list[str] = []
    i = 0
    while i < len(children):
        token = children[i]
        t = token.type
        if t == "text":
            out.append(escape_html(token.content))
        elif t == "code_inline":
            out.append("<code>" + escape_html(token.content) + "</code>")
        elif t == "strong_open":
            inner, i = _collect_inline_until(children, i + 1, "strong_close")
            out.append("<b>" + inner + "</b>")
        elif t == "em_open":
            inner, i = _collect_inline_until(children, i + 1, "em_close")
            out.append("<i>" + inner + "</i>")
        elif t == "s_open":
            inner, i = _collect_inline_until(children, i + 1, "s_close")
            out.append("<s>" + inner + "</s>")
        elif t == "link_open":
            href = token.attrGet("href") or ""
            inner, i = _collect_inline_until(children, i + 1, "link_close")
            if href.lower().startswith(_ALLOWED_HREF):
                safe = escape_html(href).replace('"', "&quot;")
                out.append(f'<a href="{safe}">{inner}</a>')
            else:
                out.append(inner)
        elif t in {"softbreak", "hardbreak"}:
            out.append("\n")
        elif t == "html_inline":
            out.append(escape_html(token.content))
        else:
            if token.content:
                out.append(escape_html(token.content))
        i += 1
    return "".join(out)


def _collect_inline_until(children: list[Token], start: int, close_type: str) -> tuple[str, int]:
    nested = children[start:]
    close_at = 0
    depth = 1
    open_type = close_type.replace("_close", "_open")
    while close_at < len(nested):
        kind = nested[close_at].type
        if kind == open_type:
            depth += 1
        elif kind == close_type:
            depth -= 1
            if depth == 0:
                break
        close_at += 1
    inner = _render_inline(nested[:close_at])
    return inner, start + close_at


def split_message(text: str, limit: int = TELEGRAM_LIMIT) -> list[str]:
    """Разбить текст на chunks ≤ limit, не разрывая fenced-блоки без закрытия."""
    if not text:
        return [""]
    if len(text) <= limit:
        return [text]
    chunks: list[str] = []
    rest = text
    while rest:
        before = len(rest)
        piece, rest = _take_chunk(rest, limit)
        if not piece or len(rest) >= before:
            piece, rest = rest[:limit], rest[limit:]
        chunks.append(piece)
    return chunks


def _best_cut(text: str, limit: int) -> int:
    window = text[:limit]
    pos = window.rfind("\n\n")
    if pos > 0:
        return pos + 2
    pos = window.rfind("\n")
    if pos > 0:
        return pos + 1
    return limit


def _take_chunk(rest: str, limit: int) -> tuple[str, str]:
    if len(rest) <= limit:
        return rest, ""
    cut = _best_cut(rest, limit)
    piece = rest[:cut]
    leftover = rest[cut:]
    if piece.count("```") % 2 == 0:
        return piece, leftover
    extra = _FENCE_CLOSE
    max_body = max(1, limit - len(extra))
    piece = rest[:max_body]
    leftover = rest[max_body:]
    if piece.count("```") % 2 == 0:
        return piece, leftover
    piece = piece + extra
    leftover = _FENCE_OPEN + leftover.lstrip("\n")
    if len(piece) > limit:
        return rest[:limit], rest[limit:]
    return piece, leftover
