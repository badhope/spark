from spark.capabilities import ModelCapabilities
from spark.core.reasoning import classify, escalate, initial_effort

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


def test_fixed_override_never_moves() -> None:
    assert initial_effort("重构多文件并跑 pytest", "low", CAPS, fixed=True) == "low"
    assert initial_effort("你好", "high", CAPS, fixed=True) == "high"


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
