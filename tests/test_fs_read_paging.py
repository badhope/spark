from __future__ import annotations

from pathlib import Path

from spark.web.routes import _MAX_READ_CHARS, _fs_read


def _collect(workdir: Path, name: str) -> tuple[str, int]:
    parts: list[str] = []
    offset = 0
    pages = 0
    while True:
        page = _fs_read(str(workdir), name, offset=offset)
        assert not page.get("error"), page
        assert page["offset"] == offset
        parts.append(page["content"])
        pages += 1
        if not page["has_more"]:
            return "".join(parts), pages
        offset = page["next_offset"]
        assert pages < 64, "分页没有收敛"


def test_large_text_file_pages_by_chars(tmp_path: Path) -> None:
    workdir = tmp_path / "ws"
    workdir.mkdir()
    body = "".join(f"{i:05d} 中文内容测试行\n" for i in range(12000))  # > _MAX_READ_CHARS 字符
    assert len(body) > _MAX_READ_CHARS
    (workdir / "big.txt").write_text(body, encoding="utf-8")

    joined, pages = _collect(workdir, "big.txt")
    assert joined == body
    assert pages >= 2


def test_first_page_is_bounded_and_flags_more(tmp_path: Path) -> None:
    workdir = tmp_path / "ws"
    workdir.mkdir()
    (workdir / "big.txt").write_text("x" * (_MAX_READ_CHARS + 5000), encoding="utf-8")

    page = _fs_read(str(workdir), "big.txt")
    assert page["content"] == "x" * _MAX_READ_CHARS
    assert page["next_offset"] == _MAX_READ_CHARS
    assert page["truncated"] is True
    assert page["has_more"] is True


def test_small_file_reports_no_more(tmp_path: Path) -> None:
    workdir = tmp_path / "ws"
    workdir.mkdir()
    (workdir / "small.txt").write_text("hello 世界\n", encoding="utf-8")

    page = _fs_read(str(workdir), "small.txt")
    assert page["content"] == "hello 世界\n"
    assert page["has_more"] is False
    assert page["truncated"] is False
