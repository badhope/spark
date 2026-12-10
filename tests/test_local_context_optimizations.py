"""本地小模型的上下文节省：重复读去重、超长工具输出截断。"""
from __future__ import annotations

import time
from pathlib import Path
from types import SimpleNamespace

from spark.core.tool_runner import ToolRunnerMixin
from spark.models import ToolCall, ToolResult


class FakeRunner(ToolRunnerMixin):
    def __init__(self, root: Path, *, provider: str = "llama_cpp") -> None:
        self.cfg = SimpleNamespace(
            provider=SimpleNamespace(name=provider),
            context=SimpleNamespace(max_fragment_chars=2000),
        )
        self.registry = SimpleNamespace(
            ctx=SimpleNamespace(sandbox=SimpleNamespace(resolve=lambda rel: root / rel))
        )


def _call(name: str = "read_file") -> ToolCall:
    return ToolCall(id="c1", name=name, arguments={})


def test_second_identical_read_returns_pointer(tmp_path: Path) -> None:
    target = tmp_path / "a.py"
    target.write_text("x = 1\n" * 100, encoding="utf-8")
    runner = FakeRunner(tmp_path)
    result = ToolResult(
        ok=True,
        payload={"path": "a.py", "content": "x = 1\n" * 100, "total_lines": 100, "first_line": 1, "last_line": 100},
    )
    first = runner._dedupe_read_result(_call(), result)
    assert "deduped" not in first.payload
    second = runner._dedupe_read_result(_call(), result)
    assert second.payload["deduped"] is True
    assert len(second.payload["content"]) < 200


def test_changed_file_is_not_deduped(tmp_path: Path) -> None:
    target = tmp_path / "a.py"
    target.write_text("x = 1\n" * 100, encoding="utf-8")
    runner = FakeRunner(tmp_path)
    body = "x = 1\n" * 100
    result = ToolResult(ok=True, payload={"path": "a.py", "content": body, "total_lines": 100})
    runner._dedupe_read_result(_call(), result)
    # 真实编辑不会发生在同一时间戳刻度内；给文件系统一个可观测的 mtime 变化。
    time.sleep(0.02)
    target.write_text("x = 2\n" * 100, encoding="utf-8")
    again = runner._dedupe_read_result(_call(), ToolResult(ok=True, payload={"path": "a.py", "content": body, "total_lines": 100}))
    assert "deduped" not in again.payload


def test_cloud_provider_output_is_not_clipped() -> None:
    runner = FakeRunner(Path("/tmp"), provider="openai_compat")
    body = "a" * 50_000
    assert runner._clip_for_local_model(_call("run_shell"), body) == body


def test_local_model_output_keeps_head_and_tail() -> None:
    runner = FakeRunner(Path("/tmp"))
    body = "a" * 30_000
    clipped = runner._clip_for_local_model(_call("run_shell"), body)
    assert len(clipped) <= 2100
    assert clipped.startswith("a" * 100)
    assert clipped.endswith("a" * 50)
    assert "clipped" in clipped


def test_short_local_output_is_untouched() -> None:
    runner = FakeRunner(Path("/tmp"))
    body = "short"
    assert runner._clip_for_local_model(_call("read_file"), body) == body
