"""Local artifact storage for the enterprise control plane.

The class lives here because the control plane is its only consumer.  It is
deliberately not a generic port: if an S3/ADLS store is added later, it should
arrive with a real consumer and a concrete adapter, not a protocol registry.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path


class LocalArtifactStore:
    """Filesystem-backed artifact store with path-escape guards."""

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _resolve(self, key: str) -> Path:
        raw = str(key).replace("\\", "/").strip()
        if not raw:
            raise ValueError("empty artifact key")
        candidate = Path(raw)
        if candidate.is_absolute():
            raise ValueError(f"absolute artifact key is not allowed: {key!r}")
        target = (self.root / raw).resolve()
        try:
            target.relative_to(self.root)
        except ValueError as exc:
            raise ValueError(f"artifact key escapes root: {key!r}") from exc
        return target

    def put(self, name: str, data: bytes) -> str:
        target = self._resolve(name)
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            dir=str(target.parent), prefix=".tmp-", suffix=".part"
        )
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
            os.replace(tmp_name, target)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
        return str(target.relative_to(self.root)).replace("\\", "/")

    def get(self, key: str) -> bytes:
        return self._resolve(key).read_bytes()

    def list(self, prefix: str = "") -> list[str]:
        out: list[str] = []
        for path in self.root.rglob("*"):
            if not path.is_file():
                continue
            rel = str(path.relative_to(self.root)).replace("\\", "/")
            if rel.startswith(prefix):
                out.append(rel)
        return sorted(out)

    def delete(self, key: str) -> bool:
        target = self._resolve(key)
        if not target.is_file():
            return False
        target.unlink()
        return True
