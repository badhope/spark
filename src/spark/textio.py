"""UTF-8 text helpers that preserve BOM and CRLF across read/edit/write.

Both the file tools and LSP workspace edits need the same round-trip contract:
match on normalized ``\n`` text, then restore the original line endings and BOM
when writing. Keeping it here avoids two copies of a deceptively easy rule.
"""

from __future__ import annotations

from pathlib import Path

UTF8_BOM = "\ufeff"


def read_text(path: Path) -> tuple[str, str, str]:
    """Return ``(text with \\n endings, original newline, BOM prefix)``."""
    raw = path.read_bytes().decode("utf-8", errors="replace")
    bom = ""
    if raw.startswith(UTF8_BOM):
        bom = UTF8_BOM
        raw = raw[len(UTF8_BOM) :]
    newline = "\r\n" if "\r\n" in raw else "\n"
    return raw.replace("\r\n", "\n"), newline, bom


def encode_text(text: str, newline: str, bom: str) -> str:
    """Restore the newline style and BOM captured by :func:`read_text`."""
    if newline == "\r\n":
        text = text.replace("\n", "\r\n")
    return bom + text
