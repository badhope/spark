from __future__ import annotations

from pathlib import Path

from spark.config import MemoryConfig, SparkConfig
from spark.memory.service import MemoryService
from spark.memory.store import GLOBAL_SCOPE, MemoryStore, workspace_scope


def _store(tmp_path: Path, **kw) -> MemoryStore:
    return MemoryStore(tmp_path / "memory.db", MemoryConfig(**kw))


def test_workspace_scope_is_stable_and_path_specific(tmp_path: Path) -> None:
    a = tmp_path / "alpha"
    b = tmp_path / "beta"
    a.mkdir()
    b.mkdir()
    assert workspace_scope(a) == workspace_scope(a)
    assert workspace_scope(a) != workspace_scope(b)
    assert workspace_scope(a).startswith("workspace:alpha:")


def test_search_scopes_exclude_other_workspaces(tmp_path: Path) -> None:
    store = _store(tmp_path)
    scope_a = workspace_scope("/tmp/alpha")
    scope_b = workspace_scope("/tmp/beta")
    store.add("全局偏好：中文回复", type="preference", scope=GLOBAL_SCOPE)
    store.add("A 项目使用 pnpm", type="project", scope=scope_a)
    store.add("B 项目使用 npm", type="project", scope=scope_b)

    hits = store.search("项目 包管理器", top_k=10, scopes=(scope_a, GLOBAL_SCOPE))
    contents = {row.content for row, _ in hits}
    assert "A 项目使用 pnpm" in contents
    assert "全局偏好：中文回复" in contents
    assert "B 项目使用 npm" not in contents

    only_global = store.list_all(scopes=(GLOBAL_SCOPE,))
    assert [row.content for row in only_global] == ["全局偏好：中文回复"]
    assert store.stats(scopes=(scope_a,))["by_scope"] == {scope_a: 1}


def test_retrieve_context_injects_workspace_plus_global(tmp_path: Path) -> None:
    cfg = SparkConfig(memory=MemoryConfig(capacity=100))
    store = MemoryStore(tmp_path / "memory.db", cfg.memory)
    service = MemoryService(store, cfg)
    scope = workspace_scope(tmp_path / "project")
    service.add_manual("用户偏好中文", "preference", 9, scope=GLOBAL_SCOPE)
    service.add_manual("本项目使用 pnpm", "project", 8, scope=scope)

    block = service.retrieve_context("项目 偏好", scope=scope)
    assert block is not None
    assert "项目使用 pnpm" in block
    assert "偏好中文" in block


def test_legacy_rows_default_to_global(tmp_path: Path) -> None:
    store = _store(tmp_path)
    mid = store.add("legacy")
    row = store.get(mid)
    assert row.scope == GLOBAL_SCOPE
    assert store.list_all(scopes=(GLOBAL_SCOPE,))[0].id == mid


def test_retention_days_can_archive_old_low_importance(tmp_path: Path) -> None:
    store = _store(tmp_path, capacity=100, retention_days=1)
    mid = store.add("old low importance", importance=1)
    raw = store._get_raw(mid)
    meta = raw["metadata"]
    meta["last_accessed"] = store._now() - 3 * 86400
    store._apply_metadata_update(mid, [("last_accessed", meta["last_accessed"])])
    archived = store.enforce_capacity()
    assert archived >= 1
    assert store.get(mid).status == "archived"
