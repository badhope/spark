"""Spark — browser-native, cross-platform AI coding application."""

import os

# Skip LiteLLM's model-cost-map fetch from raw.githubusercontent.com, which is
# unreachable from mainland China and burns ~9s of connection retries on every
# process start. The bundled local map ships in the wheel; users can opt back
# into remote refreshes by setting the variable to False explicitly.
# Must run before the first litellm import anywhere in the package (litellm
# reads this variable at import time), so it lives at the package root —
# every entry point (cli/web/desktop) imports spark first.
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")


def _force_utf8_stdio() -> None:
    """Make console output survive a non-UTF-8 Windows code page.

    Legacy Windows consoles default to cp1252/cp936, where ``print("✦ …")``
    raises UnicodeEncodeError and kills the process. The frozen EXE hit exactly
    that on `spark.exe --version` (smoke test caught it); the same would happen
    to any Windows user typing the command in cmd.exe.

    ``errors="replace"`` is the key part: a console that cannot render a glyph
    must degrade to '?', never crash the CLI.
    """
    import sys

    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        if stream is None:
            continue
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except (AttributeError, ValueError, OSError):
            # Non-reconfigurable stream (redirected to a pipe wrapper, or an
            # embedder's custom object): leave it alone.
            continue


_force_utf8_stdio()


def _resolve_version() -> str:
    """Single source of truth: the source tree's pyproject.toml.

    The container ships a pre-built dependency tree and its own pyproject,
    both of which can lag behind the code. The package-local VERSION file is
    written by the release step, travels with ``src``, and therefore wins;
    pyproject and installed metadata stay as fallbacks for source checkouts.
    """
    try:
        # A VERSION file inside the package travels with the code; the ops
        # image keeps its own (older) pyproject, so this must win.
        from pathlib import Path

        version_file = Path(__file__).resolve().parent / "VERSION"
        return version_file.read_text(encoding="utf-8").strip()
    except Exception:  # pragma: no cover - source-less/frozen deployments
        pass
    try:
        import tomllib
        from pathlib import Path

        pyproject = Path(__file__).resolve().parent.parent.parent / "pyproject.toml"
        with pyproject.open("rb") as fh:
            return str(tomllib.load(fh)["project"]["version"])
    except Exception:  # pragma: no cover - frozen/source-less deployments
        pass
    try:
        from importlib.metadata import PackageNotFoundError, version

        try:
            return version("spark-agent")
        except PackageNotFoundError:
            pass
    except Exception:  # pragma: no cover - importlib always present on 3.11+
        pass
    return "0.0.0"


__version__ = _resolve_version()
