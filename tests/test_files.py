"""Тесты файловой песочницы."""

from __future__ import annotations

import threading
from pathlib import Path

from agent.tools import files
from agent.tools.files import MAX_READ_BYTES


def test_write_read_append(tmp_path):
    files.set_workspace(tmp_path)
    written = files.write_file("notes.txt", "hello")
    assert written["path"] == "notes.txt"
    assert written["bytes_written"] == 5
    assert files.read_file("notes.txt")["content"] == "hello"
    appended = files.write_file("notes.txt", "!", mode="a")
    assert appended["bytes_written"] == 1
    assert files.read_file("notes.txt")["content"] == "hello!"


def test_nested_dirs(tmp_path):
    files.set_workspace(tmp_path)
    files.write_file("a/b/c.txt", "x")
    assert files.read_file("a/b/c.txt")["content"] == "x"


def test_reject_parent_and_absolute(tmp_path):
    files.set_workspace(tmp_path)
    assert files.write_file("../evil.txt", "x")["error"] == "доступ запрещён"
    assert files.read_file("../evil.txt")["error"] == "доступ запрещён"
    abs_path = str(Path.cwd() / "x.txt")
    assert files.write_file(abs_path, "x")["error"] == "доступ запрещён"


def test_read_missing(tmp_path):
    files.set_workspace(tmp_path)
    result = files.read_file("nope.txt")
    assert "error" in result


def test_truncate_large_file(tmp_path):
    files.set_workspace(tmp_path)
    payload = "a" * (MAX_READ_BYTES + 50)
    path = tmp_path / "big.txt"
    path.write_text(payload, encoding="utf-8")
    result = files.read_file("big.txt")
    assert result["truncated"] is True
    assert len(result["content"]) == MAX_READ_BYTES


def test_list_files(tmp_path):
    files.set_workspace(tmp_path)
    files.write_file("a.txt", "aa")
    files.write_file("dir/b.txt", "b")
    listed = files.list_files()["files"]
    paths = {item["path"] for item in listed}
    assert "a.txt" in paths
    assert "dir/b.txt" in paths
    sizes = {item["path"]: item["size"] for item in listed}
    assert sizes["a.txt"] == 2


def test_contextvar_isolates_threads(tmp_path):
    dir_a = tmp_path / "a"
    dir_b = tmp_path / "b"
    errors: list[str] = []
    seen: dict[str, str] = {}

    def worker(label: str, root: Path) -> None:
        try:
            files.set_workspace(root)
            files.write_file("x.txt", label)
            seen[label] = files.read_file("x.txt")["content"]
        except Exception as exc:
            errors.append(f"{label}: {exc}")

    t1 = threading.Thread(target=worker, args=("one", dir_a))
    t2 = threading.Thread(target=worker, args=("two", dir_b))
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    assert errors == []
    assert seen == {"one": "one", "two": "two"}
    assert (dir_a / "x.txt").read_text(encoding="utf-8") == "one"
    assert (dir_b / "x.txt").read_text(encoding="utf-8") == "two"
