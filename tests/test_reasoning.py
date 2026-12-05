from spark.capabilities import ModelCapabilities
from spark.core.reasoning import (
    classify,
    escalate,
    initial_effort,
    initial_effort_with_reason,
    is_continuation,
)

CAPS = ModelCapabilities()


def test_classify_simple_and_hard() -> None:
    assert classify("你好，在吗？") == "low"
    assert classify("list files") == "low"
    assert classify("重构 src/spark/core/loop.py 的并发执行，并跑 pytest 修复失败") == "high"
    assert classify("这个模块为什么这样设计？") == "medium"


def test_initial_effort_moves_around_base() -> None:
    assert initial_effort("你好", "medium", CAPS) == "low"
    assert initial_effort("重构多文件并跑 pytest", "medium", CAPS) == "high"
    assert initial_effort("重构多文件并跑 pytest", "low", CAPS) == "medium"


def test_effort_decision_explains_itself() -> None:
    assert initial_effort_with_reason("你好", "medium", CAPS) == ("low", "greeting")
    assert initial_effort_with_reason("重构多文件并跑 pytest", "medium", CAPS) == ("high", "complex")
    assert initial_effort_with_reason("重构多文件并跑 pytest", "low", CAPS, fixed=True) == ("low", "fixed")
    assert initial_effort_with_reason("你好", "medium", ModelCapabilities(reasoning_levels=[])) == (None, "")


def test_fixed_override_never_moves() -> None:
    assert initial_effort("重构多文件并跑 pytest", "low", CAPS, fixed=True) == "low"
    assert initial_effort("你好", "high", CAPS, fixed=True) == "high"


def test_continuation_detection() -> None:
    assert is_continuation("继续")
    assert is_continuation("继续修复这个 bug")
    assert is_continuation("go on")
    assert not is_continuation("你好")
    assert not is_continuation("重构多文件并跑 pytest")


def test_empty_capabilities_sends_no_effort() -> None:
    caps = ModelCapabilities(reasoning_levels=[])
    assert initial_effort("你好", "medium", caps) is None
    assert escalate("medium", caps) is None


def test_escalate_caps_at_highest() -> None:
    assert escalate("low", CAPS) == "medium"
    assert escalate("medium", CAPS) == "high"
    assert escalate("high", CAPS) == "high"


def test_sparse_capability_table_clamps() -> None:
    caps = ModelCapabilities(reasoning_levels=["low", "high"], default_reasoning="low")
    assert initial_effort("你好", "medium", caps) == "low"
    assert initial_effort("重构多文件并跑 pytest", "high", caps) == "high"
    assert initial_effort("重构多文件并跑 pytest", "low", caps) == "high"
