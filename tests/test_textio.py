from __future__ import annotations

from pathlib import Path

from spark.textio import encode_text, read_text


def test_read_text_preserves_crlf_and_bom(tmp_path: Path) -> None:
    path = tmp_path / "crlf.txt"
    path.write_bytes("\ufeffa\r\nb\r\n".encode("utf-8"))

    text, newline, bom = read_text(path)

    assert text == "a\nb\n"
    assert newline == "\r\n"
    assert bom == "\ufeff"
    assert encode_text(text, newline, bom).encode("utf-8") == "\ufeffa\r\nb\r\n".encode("utf-8")


def test_read_text_plain_lf_has_no_bom(tmp_path: Path) -> None:
    path = tmp_path / "plain.txt"
    path.write_text("a\nb\n", encoding="utf-8")

    text, newline, bom = read_text(path)

    assert text == "a\nb\n"
    assert newline == "\n"
    assert bom == ""
    assert encode_text(text, newline, bom) == "a\nb\n"
