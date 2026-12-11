from __future__ import annotations

from pathlib import Path

from spark.config import SparkConfig
from spark.memory.service import MemoryService
from spark.memory.store import MemoryStore, workspace_scope
from spark.platform.config.writer import save_config
from spark.web._handlers_chat import _make_event_collector, _memory_recording_enabled


def _trace(name: str, arguments: dict | None = None, ok: bool = True) -> dict:
    return {"name": name, "arguments": arguments or {}, "ok": ok}


def _service(tmp_path: Path) -> tuple[MemoryService, MemoryStore, SparkConfig]:
    cfg = SparkConfig()
    cfg.provider.name = "mock"
    cfg.memory.enabled = True
    cfg.memory.auto_extract = False
    cfg.memory.procedure_enabled = True
    cfg.memory.embedding_enabled = False
    store = MemoryStore(tmp_path / "memory.db", cfg.memory)
    return MemoryService(store, cfg), store, cfg


def _success_trace() -> list[dict]:
    return [
        _trace("write_file", {"path": "src/auth/login.py"}),
        _trace("run_tests", {"command": "pytest tests/test_login.py -q"}),
        _trace("read_file", {"path": "src/auth/login.py"}),
    ]


def _record(svc: MemoryService, scope: str, trace: list[dict], **overrides) -> dict:
    kwargs = {
        "user_text": "修复登录按钮并跑测试",
        "assistant_text": "已修复登录按钮，测试通过。",
        "tool_trace": trace,
        "session_id": "s1",
        "scope": scope,
        "turn_ok": True,
    }
    kwargs.update(overrides)
    return svc.record_procedure(**kwargs)


def test_successful_verified_turn_creates_procedure_card(tmp_path: Path) -> None:
    svc, store, _ = _service(tmp_path)
    scope = workspace_scope(tmp_path / "project-a")
    result = _record(svc, scope, _success_trace())
    assert result["action"] == "ADD"
    rows = store.all_active(scopes=(scope,))
    assert len(rows) == 1
    row = rows[0]
    assert row.type == "procedure"
    assert row.content.startswith("触发：")
    assert "步骤：" in row.content and "验证：" in row.content
    assert len(row.content) <= 400


def test_record_turn_captures_procedure_even_without_llm_extraction(tmp_path: Path) -> None:
    svc, _store, _cfg = _service(tmp_path)
    scope = workspace_scope(tmp_path / "project-a")
    result = svc.record_turn(
        user_text="修复登录按钮并跑测试",
        assistant_text="已修复，测试通过。",
        tool_summary="write_file | run_tests",
        tool_trace=_success_trace(),
        session_id="s1",
        scope=scope,
    )
    assert result["procedure"]["action"] == "ADD"


def test_failed_or_unverified_turns_do_not_create_cards(tmp_path: Path) -> None:
    svc, store, _ = _service(tmp_path)
    scope = workspace_scope(tmp_path / "project-a")
    assert _record(svc, scope, _success_trace(), turn_ok=False)["reason"] == "turn_failed"
    failed_trace = _success_trace()
    failed_trace[1]["ok"] = False
    assert _record(svc, scope, failed_trace)["reason"] == "tool_failed"
    no_verify = [
        _trace("write_file", {"path": "a.py"}),
        _trace("read_file", {"path": "a.py"}),
    ]
    assert _record(svc, scope, no_verify)["reason"] == "no_verification"
    read_and_test = [
        _trace("read_file", {"path": "a.py"}),
        _trace("run_tests", {"command": "pytest -q"}),
    ]
    assert _record(svc, scope, read_and_test)["reason"] == "no_mutation"
    assert store.all_active(scopes=(scope,)) == []


def test_same_trigger_is_deduplicated(tmp_path: Path) -> None:
    svc, store, _ = _service(tmp_path)
    scope = workspace_scope(tmp_path / "project-a")
    assert _record(svc, scope, _success_trace())["action"] == "ADD"
    duplicate = _record(svc, scope, _success_trace())
    assert duplicate["action"] == "skip"
    assert duplicate["reason"] == "duplicate"
    assert len(store.all_active(scopes=(scope,))) == 1


def test_procedure_is_workspace_scoped_and_retrievable(tmp_path: Path) -> None:
    svc, store, _ = _service(tmp_path)
    scope_a = workspace_scope(tmp_path / "project-a")
    scope_b = workspace_scope(tmp_path / "project-b")
    result = _record(svc, scope_a, _success_trace())
    assert result["action"] == "ADD"
    assert store.all_active(scopes=(scope_b,)) == []
    context = svc.retrieve_context("修复登录按钮", scope=scope_a)
    assert context is not None
    assert "[procedure]" in context
    assert "触发：" in context


def test_procedure_switch_disables_capture(tmp_path: Path) -> None:
    svc, store, cfg = _service(tmp_path)
    cfg.memory.procedure_enabled = False
    scope = workspace_scope(tmp_path / "project-a")
    result = _record(svc, scope, _success_trace())
    assert result["action"] == "disabled"
    assert store.all_active(scopes=(scope,)) == []


def test_chat_event_collector_fills_structured_trace() -> None:
    from types import SimpleNamespace

    collector = {"text": "", "tools": [], "tool_trace": [], "mutated": False, "failed": False}
    collect = _make_event_collector(None, "s1", collector)

    def tool_end(name: str, arguments: dict, ok: bool) -> None:
        event = SimpleNamespace(
            type="tool_end",
            tool_call=SimpleNamespace(name=name, arguments=arguments),
            result=SimpleNamespace(ok=ok, payload={"ok": ok}),
        )
        collect(event)

    tool_end("write_file", {"path": "src/auth/login.py"}, True)
    tool_end("run_tests", {"command": "pytest -q"}, False)
    assert collector["tool_trace"] == [
        {"name": "write_file", "arguments": {"path": "src/auth/login.py"}, "ok": True},
        {"name": "run_tests", "arguments": {"command": "pytest -q"}, "ok": False},
    ]


def test_procedure_flag_persists_to_toml(tmp_path: Path) -> None:
    import tomlkit

    cfg = SparkConfig()
    cfg.memory.procedure_enabled = False
    path = save_config(cfg, tmp_path / "config.toml")
    parsed = tomlkit.parse(path.read_text(encoding="utf-8"))
    assert parsed["memory"]["procedure_enabled"] is False


def test_procedure_capture_can_run_when_fact_extraction_is_off(tmp_path: Path) -> None:
    _svc, _store, cfg = _service(tmp_path)
    cfg.memory.auto_extract = False
    cfg.memory.procedure_enabled = True
    cfg.provider.name = "openai-compatible"
    assert _memory_recording_enabled(cfg) is True
    cfg.memory.procedure_enabled = False
    assert _memory_recording_enabled(cfg) is False
