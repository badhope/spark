"""思考型模型的空正文必须有明确原因，不能给用户一个空气泡。"""
from __future__ import annotations

from spark.providers.openai_compat import _truncated_answer_hint


def test_length_without_text_gets_a_hint() -> None:
    hint = _truncated_answer_hint(0, False, "length")
    assert hint and "max_tokens" in hint


def test_real_answer_is_left_alone() -> None:
    assert _truncated_answer_hint(42, False, "length") is None


def test_tool_call_round_is_left_alone() -> None:
    assert _truncated_answer_hint(0, True, "length") is None


def test_other_finish_reasons_are_not_explained_as_truncation() -> None:
    assert _truncated_answer_hint(0, False, "stop") is None
    assert _truncated_answer_hint(0, False, None) is None
