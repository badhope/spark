"""Small atomic JSON writer shared by local indexes and trust manifests.

All call sites previously hand-rolled the same temp-file + replace sequence.
Keeping it in one place makes the durability rule explicit and prevents one
caller from forgetting ``mkdir`` or fsync-adjacent cleanup.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def write_json(
    path: Path,
    data: Any,
    *,
    indent: int | None = None,
    sort_keys: bool = False,
    newline: bool = False,
    mkdir: bool = False,
) -> None:
    if mkdir:
        path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(
        data, ensure_ascii=False, indent=indent, sort_keys=sort_keys
    )
    if newline:
        payload += "\n"
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(payload, encoding="utf-8")
    tmp.replace(path)
