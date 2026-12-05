"""Тесты md→Telegram HTML и split_message."""

from __future__ import annotations

from bot.formatting import md_to_telegram_html, split_message


def test_escape_specials():
    assert md_to_telegram_html("a < b & c > d") == "a &lt; b &amp; c &gt; d"


def test_bold_italic_code_pre_link():
    html = md_to_telegram_html("**bold** and *italic* and `code`")
    assert "<b>bold</b>" in html
    assert "<i>italic</i>" in html
    assert "<code>code</code>" in html
    html = md_to_telegram_html("_also_")
    assert "<i>also</i>" in html
    html = md_to_telegram_html("```\nprint(1)\n```")
    assert "<pre>print(1)</pre>" in html
    html = md_to_telegram_html("[docs](https://example.com)")
    assert '<a href="https://example.com">docs</a>' in html
    html = md_to_telegram_html("[x](javascript:alert(1))")
    assert "<a " not in html
    assert "x" in html
    html = md_to_telegram_html("~~gone~~")
    assert "<s>gone</s>" in html
    html = md_to_telegram_html("# Title")
    assert "<b>Title</b>" in html
    html = md_to_telegram_html("- one\n- two")
    assert "• one" in html
    assert "• two" in html


def test_table_becomes_pre():
    md = "| a | b |\n| --- | --- |\n| 1 | 2 |"
    html = md_to_telegram_html(md)
    assert html.startswith("<pre>")
    assert html.endswith("</pre>")
    assert "|" in html


def test_unknown_md_as_text():
    html = md_to_telegram_html("hello world")
    assert html == "hello world"
    assert "<" not in html


def test_split_short():
    assert split_message("hi", 10) == ["hi"]


def test_split_paragraphs():
    text = "aaa\n\nbbb\n\nccc"
    chunks = split_message(text, 8)
    assert all(len(c) <= 8 for c in chunks)
    assert "".join(chunks).replace("\n", "") == "aaabbbccc"


def test_split_hard():
    text = "abcdefghij"
    chunks = split_message(text, 4)
    assert chunks == ["abcd", "efgh", "ij"]
    assert all(len(c) <= 4 for c in chunks)


def test_split_reopens_fence():
    body = "```\n" + ("x" * 20) + "\n```"
    chunks = split_message(body, 12)
    assert all(len(c) <= 12 for c in chunks)
    assert chunks[0].count("```") >= 2 or chunks[0].endswith("```")
    assert any(c.startswith("```") for c in chunks[1:])


def test_long_fenced_chunks_have_balanced_pre():
    body = "intro\n\n```python\n" + ("print(1)\n" * 800) + "```\n\nend"
    md_chunks = split_message(body)
    assert len(md_chunks) > 1
    htmls = [md_to_telegram_html(c) for c in md_chunks]
    for html in htmls:
        assert html.count("<pre>") == html.count("</pre>")


def test_pipe_inside_fence_stays_in_one_pre():
    html = md_to_telegram_html("```\nx = a | b\n```")
    assert html.count("<pre>") == 1
    assert html.count("</pre>") == 1
    assert "x = a | b" in html


def test_split_all_chunks_within_limit():
    text = ("para\n\n" * 50) + "```\ncode\n```\n" + ("z" * 100)
    chunks = split_message(text, 40)
    assert all(len(c) <= 40 for c in chunks)
    assert "".join(c.replace("```", "") for c in chunks).count("z") == 100
