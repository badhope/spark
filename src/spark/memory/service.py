"""Memory service: auto-extraction, retrieval, consolidation, and manual CRUD."""
from __future__ import annotations

import logging
import re
import threading
import time
from typing import Any

logger = logging.getLogger(__name__)

from spark.asyncutil import run_coroutine_sync
from spark.config import SparkConfig, env_api_key
from spark.memory.extractor import (
    consolidate_group,
    extract_facts,
    redact_secrets,
    resolve_operations,
)
from spark.memory.llm import embed_texts
from spark.memory.store import GLOBAL_SCOPE, MemoryRow, MemoryStore

EXPLICIT_RE = re.compile(r"记住|请记|remember|memorize|keep in mind", re.IGNORECASE)

EMBED_RETRY_SECS = 600
PROCEDURE_PREFIX = "触发："
_PROCEDURE_ACTION_PREFIXES = (
    "write", "edit", "apply", "create", "replace", "delete", "move",
    "shell", "run_", "git_", "notebook_",
)
_PROCEDURE_VERIFY_HINTS = (
    "pytest", "npm test", "pnpm test", "yarn test", "bun test",
    "go test", "cargo test", "make test", "ruff", "mypy", "pyright", "tsc",
)


def _kw_jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    union = len(a | b)
    return inter / union if union else 0.0


def _clean_prompt(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _tool_is_action(trace: dict) -> bool:
    name = str(trace.get("name") or "")
    # A test/check command is verification, not a mutation: a read+test turn
    # must not be captured as a reusable procedure.
    if _tool_is_verification(name, trace.get("arguments")):
        return False
    return name.lower().startswith(_PROCEDURE_ACTION_PREFIXES)


def _tool_is_verification(name: str, arguments: Any) -> bool:
    lowered = name.lower()
    if lowered in {"test", "pytest"} or re.search(r"(^|[_.-])tests?($|[_.-])", lowered):
        return True
    if not isinstance(arguments, dict):
        return False
    command = str(arguments.get("command") or arguments.get("cmd") or "").lower()
    return any(hint in command for hint in _PROCEDURE_VERIFY_HINTS)


def _tool_step_label(trace: dict) -> str:
    name = str(trace.get("name") or "tool")
    args = trace.get("arguments")
    detail = ""
    if isinstance(args, dict):
        for key in ("command", "cmd", "path", "file_path", "file", "pattern", "query", "url", "name"):
            value = args.get(key)
            if value not in (None, "", [], {}):
                detail = str(value)
                break
    elif args not in (None, "", [], {}):
        detail = str(args)
    detail = redact_secrets(detail).replace("\n", " ").strip()
    return f"{name}({detail[:32]})" if detail else name[:48]


def _format_procedure(
    prompt: str, traces: list[dict], verify: list[str]
) -> str:
    """Keep the card under MemoryStore's 400-char document limit."""
    steps: list[str] = []
    for trace in traces:
        label = _tool_step_label(trace)
        if not steps or steps[-1] != label:
            steps.append(label)
        if len(steps) >= 5:
            break
    lines = [
        f"{PROCEDURE_PREFIX}{prompt[:90]}",
        "步骤：" + " → ".join(steps),
        "验证：" + ("、".join(verify[:3]) if verify else "未显式验证"),
        f"证据：{len(traces)} 次工具调用全部成功，回合未报错",
    ]
    return "\n".join(lines)[:400]


def _build_transcript(user_text: str, assistant_text: str, tool_summary: str) -> str:
    pieces = [f"user: {user_text[:2000]}"]
    if assistant_text:
        pieces.append(f"assistant: {assistant_text[:2000]}")
    if tool_summary:
        pieces.append(f"tools: {tool_summary[:1500]}")
    return "\n".join(pieces)


class _UnionFind:
    def __init__(self, size: int) -> None:
        self.parent = list(range(size))

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def _candidate_pairs(token_sets: list[set[str]]) -> set[tuple[int, int]]:
    # Compare only pairs that share at least one keyword; a full O(M^2) sweep
    # with 1536-dim embeddings was ~32s at 500 rows.
    inverted: dict[str, list[int]] = {}
    for i, tokens in enumerate(token_sets):
        for token in tokens:
            inverted.setdefault(token, []).append(i)
    candidates: set[tuple[int, int]] = set()
    for members in inverted.values():
        if len(members) < 2 or len(members) > 200:
            continue
        for a_pos in range(len(members)):
            for b_pos in range(a_pos + 1, len(members)):
                a, b = members[a_pos], members[b_pos]
                candidates.add((a, b) if a < b else (b, a))
    return candidates


def _cluster_close(
    i: int, j: int, token_sets: list[set[str]], emb_map: dict[int, list[float]]
) -> bool:
    from spark.memory.store import cosine

    kw = _kw_jaccard(token_sets[i], token_sets[j])
    if kw > 0.5:
        return True
    return bool(
        i in emb_map
        and j in emb_map
        and kw > 0.12
        and cosine(emb_map[i], emb_map[j]) > 0.88
    )


class MemoryService:
    def __init__(self, store: MemoryStore, cfg: SparkConfig) -> None:
        self.store = store
        self.cfg = cfg
        self.embedding_available: bool | None = None
        self.embedding_checked_at = 0.0
        self._embedding_config: tuple[str, str, str, str] | None = None
        self._lock = threading.RLock()

    # ---------- embeddings ----------

    def _llm_ready(self) -> bool:
        p = self.cfg.provider
        return (
            p.name != "mock"
            and bool(p.base_url)
            and bool(p.api_key or p.name == "ollama")
        )

    def _embed(self, texts: list[str]) -> list[list[float]] | None:
        if not self.cfg.memory.enabled:
            self._embedding_config = None
            return None
        # P0 修复：向量检索显式 opt-in（memory.embedding_enabled，默认关）。
        # 默认配置曾把 /embeddings 请求打到 chat 端点（如 DeepSeek，无该路由），
        # 每轮失败降级关键词——宣传与实际不符。现在不开启就静默跳过。
        if not getattr(self.cfg.memory, "embedding_enabled", False):
            self._embedding_config = None
            return None
        p = self.cfg.provider
        base_url = self.cfg.memory.embedding_base_url or p.base_url
        same_target = base_url.rstrip("/") == p.base_url.rstrip("/")
        api_key = self.cfg.memory.embedding_api_key or ((p.api_key or env_api_key(self.cfg)) if same_target else "") or "ollama"
        embedding_config = (base_url, api_key, self.cfg.memory.embedding_model, p.name)
        now = time.time()
        if (
            self.embedding_available is False
            and self._embedding_config == embedding_config
            and now - self.embedding_checked_at < EMBED_RETRY_SECS
        ):
            return None
        self._embedding_config = embedding_config

        def _run_embed():
            return embed_texts(
                base_url=base_url,
                api_key=api_key,
                model=self.cfg.memory.embedding_model,
                texts=texts,
            )

        try:
            vecs = run_coroutine_sync(_run_embed(), timeout=60)
        except Exception:
            # 超时或异常时降级为不可用
            logger.warning("embedding 可用性检查失败", exc_info=True)
            vecs = None
        self.embedding_checked_at = now
        if vecs is None:
            self.embedding_available = False
            return None
        self.embedding_available = True
        return vecs

    # ---------- retrieval ----------

    def search(
        self,
        query: str,
        top_k: int | None = None,
        scopes: tuple[str, ...] | list[str] | None = None,
    ) -> list[tuple[MemoryRow, float]]:
        vecs = self._embed([query])
        q_emb = vecs[0] if vecs else None
        hits = self.store.search(
            query, top_k=top_k, query_embedding=q_emb, scopes=scopes
        )
        return self._maybe_rerank(query, hits, top_k)

    def _maybe_rerank(
        self,
        query: str,
        hits: list[tuple[MemoryRow, float]],
        top_k: int | None,
    ) -> list[tuple[MemoryRow, float]]:
        """可选重排：FlagEmbedding（bge-reranker-v2-m3）若已安装则对候选重排。

        未安装 / 加载失败时静默保持原序（RRF 已保证基础质量），不引入硬依赖。
        """
        if not self.cfg.memory.rerank_model:
            self._reranker_cache = (None, None)
            return hits
        if not hits or top_k == 0:
            return hits
        try:
            from FlagEmbedding import FlagReranker  # type: ignore[import-not-found]

            reranker = self._get_reranker(FlagReranker)
            if reranker is None:
                return hits
            top = min(len(hits), (top_k or self.cfg.memory.top_k) * 2)
            pairs = [[query, row.content] for row, _ in hits[:top]]
            scores = reranker.compute_score(pairs, normalize=True)
            if not isinstance(scores, (list, tuple)):
                scores = [scores]
            ranked = sorted(
                zip(hits[:top], scores, strict=True), key=lambda x: x[1], reverse=True
            )
            return [(row, float(s)) for (row, _), s in ranked][
                : (top_k or self.cfg.memory.top_k)
            ]
        except ImportError:
            return hits
        except Exception:
            logger.debug("reranker 重排失败，保持原序", exc_info=True)
            return hits

    _reranker_cache: tuple = (None, None)

    def _get_reranker(self, cls) -> Any | None:
        """缓存已加载的 reranker（模型一次性加载，进程内复用）。"""
        model_name = self.cfg.memory.rerank_model
        if not model_name:
            self._reranker_cache = (None, None)
            return None
        cached, cached_name = self._reranker_cache
        if cached is not None and cached_name == model_name:
            return cached
        self._reranker_cache = (None, None)
        try:
            model = cls(model_name, device="cpu")
            self._reranker_cache = (model, model_name)
            return model
        except Exception:
            logger.warning("加载 reranker %s 失败，跳过重排", model_name)
            return None

    def retrieve_context(
        self,
        query: str,
        top_k: int | None = None,
        scope: str | None = None,
    ) -> str | None:
        if not self.cfg.memory.enabled:
            return None
        # A workspace sees its own memories plus explicit global preferences;
        # it never sees another workspace's project memory.
        scopes = (scope, GLOBAL_SCOPE) if scope else None
        with self._lock:
            hits = self.search(query, top_k=top_k, scopes=scopes)
            if not hits:
                return None
            procedures = [
                (row, score) for row, score in hits if row.type == "procedure"
            ]
            others = [(row, score) for row, score in hits if row.type != "procedure"]
            # Procedures are high-signal but can crowd out preferences/facts.
            # Two at a time, then the normal memory hits.
            ordered = procedures[:2] + others
            if not getattr(self.cfg.memory, "procedure_enabled", True):
                ordered = others
            lines = []
            for row, _score in ordered:
                self.store.touch_access(row.id)
                content = row.content
                if row.type == "procedure" and len(content) > 600:
                    content = content[:600] + "…"
                lines.append(f"- [{row.type}] {content}")
        return "<long_term_memory>\n" + "\n".join(lines) + "\n</long_term_memory>"

    # ---------- recording ----------

    def record_procedure(
        self,
        *,
        user_text: str,
        assistant_text: str,
        tool_trace: list[dict] | None,
        session_id: str,
        scope: str,
        turn_ok: bool,
    ) -> dict:
        """Capture a compact, reusable procedure from a verified successful turn.

        This is intentionally conservative: no explicit test/check command means
        no card. Cards are workspace-scoped, deduplicated by trigger, and stored
        as a normal memory row so they can be listed, disabled and deleted.
        """
        if not self.cfg.memory.enabled or not getattr(
            self.cfg.memory, "procedure_enabled", True
        ):
            return {"action": "disabled"}
        prompt = redact_secrets(_clean_prompt(user_text))
        if not turn_ok:
            return {"action": "skip", "reason": "turn_failed"}
        if len(prompt) < 8 or prompt.startswith("/"):
            return {"action": "skip", "reason": "prompt_too_short"}
        if not str(assistant_text or "").strip():
            return {"action": "skip", "reason": "empty_answer"}
        traces = [
            t for t in (tool_trace or [])
            if isinstance(t, dict) and str(t.get("name") or "").strip()
        ]
        if len(traces) < 2:
            return {"action": "skip", "reason": "too_few_tools"}
        if any(not bool(t.get("ok")) for t in traces):
            return {"action": "skip", "reason": "tool_failed"}
        if not any(_tool_is_action(t) for t in traces):
            return {"action": "skip", "reason": "no_mutation"}
        verify: list[str] = []
        for trace in traces:
            name = str(trace.get("name") or "")
            if _tool_is_verification(name, trace.get("arguments")):
                label = _tool_step_label(trace)
                if label not in verify:
                    verify.append(label)
        if not verify:
            return {"action": "skip", "reason": "no_verification"}

        first_line = f"{PROCEDURE_PREFIX}{prompt[:90]}"
        with self._lock:
            for row in self.store.all_active(scopes=(scope,)):
                if (
                    row.type == "procedure"
                    and row.content.splitlines()
                    and row.content.splitlines()[0] == first_line
                ):
                    return {
                        "action": "skip",
                        "reason": "duplicate",
                        "id": row.id,
                    }
            content = _format_procedure(prompt, traces, verify)
            memory_id = self.store.add(
                content,
                type="procedure",
                importance=7.0,
                source_session=session_id,
                scope=scope,
            )
            archived = self.store.enforce_capacity(scopes=(scope,))
        return {
            "action": "ADD",
            "id": memory_id,
            "content": content,
            "archived": archived,
        }

    def record_turn(
        self,
        *,
        user_text: str,
        assistant_text: str,
        tool_summary: str,
        session_id: str,
        scope: str = GLOBAL_SCOPE,
        tool_trace: list[dict] | None = None,
        turn_ok: bool = True,
    ) -> dict:
        procedure = self.record_procedure(
            user_text=user_text,
            assistant_text=assistant_text,
            tool_trace=tool_trace,
            session_id=session_id,
            scope=scope,
            turn_ok=turn_ok,
        )
        if (
            not self.cfg.memory.enabled
            or not self.cfg.memory.auto_extract
            or not self._llm_ready()
        ):
            return {"extracted": 0, "ops": [], "conflicts": [], "procedure": procedure}
        user_text = redact_secrets(user_text)
        assistant_text = redact_secrets(assistant_text)
        tool_summary = redact_secrets(tool_summary)
        transcript = _build_transcript(user_text, assistant_text, tool_summary)
        explicit = bool(EXPLICIT_RE.search(user_text))
        candidates, extract_error = self._extract_candidates(transcript, explicit)
        if extract_error:
            return {"extracted": 0, "ops": [], "conflicts": [], "error": extract_error, "procedure": procedure}
        if not candidates:
            return {"extracted": 0, "ops": [], "conflicts": [], "procedure": procedure}

        with self._lock:
            similar = self._similar_lookup(candidates, scope)
            target_versions = self._target_versions(similar)
            ops, resolve_error = self._resolve_ops(candidates, similar)
            if resolve_error:
                return {
                    "extracted": len(candidates),
                    "ops": [],
                    "conflicts": [],
                    "error": resolve_error,
                    "procedure": procedure,
                }
            vec_map = self._embed_texts(ops)
            applied, conflicts, archived = self._apply_operations(
                ops, target_versions, vec_map, session_id, scope
            )
        return {
            "extracted": len(candidates),
            "ops": applied,
            "archived": archived,
            "conflicts": conflicts,
            "procedure": procedure,
        }

    def _extract_candidates(self, transcript: str, explicit: bool) -> tuple[list, str]:
        p = self.cfg.provider
        try:
            candidates = run_coroutine_sync(
                extract_facts(
                    transcript=transcript,
                    base_url=p.base_url,
                    api_key=p.api_key or "ollama",
                    model=p.model,
                    explicit=explicit,
                )
            )
        except Exception as exc:  # aqg: top-level boundary
            return [], str(exc)
        return list(candidates), ""

    def _similar_lookup(
        self, candidates: list, scope: str = GLOBAL_SCOPE
    ) -> dict[int, list[tuple[MemoryRow, float]]]:
        similar: dict[int, list[tuple[MemoryRow, float]]] = {}
        for i, cand in enumerate(candidates):
            # Consolidation is intentionally scope-exact: a project memory must
            # not rewrite a global preference just because the text is similar.
            similar[i] = self.search(cand.content, top_k=3, scopes=(scope,))
        return similar

    @staticmethod
    def _target_versions(
        similar: dict[int, list[tuple[MemoryRow, float]]],
    ) -> dict[int, MemoryRow]:
        target_versions: dict[int, MemoryRow] = {}
        for hits in similar.values():
            for row, _score in hits:
                target_versions[row.id] = row
        return target_versions

    def _resolve_ops(self, candidates: list, similar: dict) -> tuple[list, str]:
        p = self.cfg.provider
        try:
            ops = run_coroutine_sync(
                resolve_operations(
                    candidates=candidates,
                    similar=similar,
                    base_url=p.base_url,
                    api_key=p.api_key or "ollama",
                    model=p.model,
                )
            )
        except Exception as exc:  # aqg: top-level boundary
            return [], str(exc)
        return list(ops), ""

    def _embed_texts(self, ops: list) -> dict[str, list[float]]:
        new_texts = [op.content for op in ops if op.action == "ADD"]
        update_texts = [
            op.content for op in ops if op.action == "UPDATE" and op.target_id
        ]
        all_texts = new_texts + update_texts
        vecs = self._embed(all_texts) if all_texts else None
        vec_map: dict[str, list[float]] = {}
        if vecs:
            for text, vec in zip(all_texts, vecs, strict=True):
                vec_map[text] = vec
        return vec_map

    def _apply_operation(
        self,
        op,
        target_versions: dict[int, MemoryRow],
        vec_map: dict[str, list[float]],
        session_id: str,
        scope: str = GLOBAL_SCOPE,
    ) -> tuple[list[dict], dict | None]:
        """应用单条 ADD/UPDATE，返回 (applied 条目列表, 冲突记录或 None)。

        UPDATE 版本冲突时不失败：降级为 ADD，冲突记录带 fallback_id。
        """
        safe_content = redact_secrets(op.content)
        conflict: dict | None = None
        if op.action == "UPDATE" and op.target_id:
            target = target_versions.get(op.target_id)
            if target is not None and self.store.update_content_if_version(
                op.target_id,
                safe_content,
                target.version,
                importance=op.importance,
                embedding=vec_map.get(op.content),
                embedding_model=self.cfg.memory.embedding_model
                if op.content in vec_map
                else None,
            ):
                return (
                    [
                        {
                            "action": "UPDATE",
                            "id": op.target_id,
                            "content": safe_content,
                        }
                    ],
                    None,
                )
            conflict = {
                "action": "UPDATE",
                "id": op.target_id,
                "expected_version": target.version if target else None,
                "reason": "version_conflict",
            }
        memory_id = self.store.add(
            safe_content,
            type=op.type,
            importance=op.importance,
            embedding=vec_map.get(op.content) or vec_map.get(safe_content),
            embedding_model=self.cfg.memory.embedding_model
            if (op.content in vec_map or safe_content in vec_map)
            else None,
            source_session=session_id,
            scope=scope,
        )
        applied = [
            {
                "action": "ADD",
                "id": memory_id,
                "content": safe_content,
                "scope": scope,
            }
        ]
        if conflict is not None:
            conflict["fallback_id"] = memory_id
        return applied, conflict

    def _apply_operations(
        self,
        ops: list,
        target_versions: dict[int, MemoryRow],
        vec_map: dict[str, list[float]],
        session_id: str,
        scope: str = GLOBAL_SCOPE,
    ) -> tuple[list[dict], list[dict], int]:
        applied: list[dict] = []
        conflicts: list[dict] = []
        with self.store.transaction():
            for op in ops:
                if op.action not in {"ADD", "UPDATE"}:
                    continue
                if op.action == "UPDATE" and not op.target_id:
                    continue
                entries, conflict = self._apply_operation(
                    op, target_versions, vec_map, session_id, scope
                )
                applied.extend(entries)
                if conflict is not None:
                    conflicts.append(conflict)
            archived = self.store.enforce_capacity(scopes=(scope,))
        return applied, conflicts, archived

    # ---------- optimization ----------

    def _similarity_clusters(
        self, scopes: tuple[str, ...] | list[str] | None = None
    ) -> list[list[MemoryRow]]:
        rows = self.store.all_active(scopes=scopes)
        token_sets = [set(r.keywords.split()) for r in rows]
        emb_map = {i: r.embedding for i, r in enumerate(rows) if r.embedding}
        union = _UnionFind(len(rows))
        for i, j in _candidate_pairs(token_sets):
            if union.find(i) == union.find(j):
                continue
            if _cluster_close(i, j, token_sets, emb_map):
                union.union(i, j)
        groups: dict[int, list[int]] = {}
        for i in range(len(rows)):
            groups.setdefault(union.find(i), []).append(i)
        return [[rows[i] for i in idxs] for idxs in groups.values() if len(idxs) >= 2]
    def optimize(
        self, scopes: tuple[str, ...] | list[str] | None = None
    ) -> dict:
        report: dict = {"consolidated_groups": 0, "archived": 0, "errors": []}
        if not self.cfg.memory.enabled:
            report["error"] = "memory disabled"
            return report
        with self._lock:
            llm_ok = self._llm_ready()
            if llm_ok:
                clusters = self._similarity_clusters(scopes)[:25]
                p = self.cfg.provider
                for cluster in clusters:
                    contents = [r.content for r in cluster]
                    try:
                        merged = run_coroutine_sync(
                            consolidate_group(
                                contents=contents,
                                base_url=p.base_url,
                                api_key=p.api_key or "ollama",
                                model=p.model,
                                capabilities=p.capabilities,
                            )
                        )
                    except Exception as exc:
                        report["errors"].append(str(exc))
                        continue
                    if not merged:
                        continue
                    content, importance = merged
                    vecs = self._embed([content])
                    self.store.add(
                        content,
                        type=cluster[0].type,
                        importance=max(importance, max(r.importance for r in cluster)),
                        embedding=vecs[0] if vecs else None,
                        embedding_model=self.cfg.memory.embedding_model
                        if vecs
                        else None,
                        scope=cluster[0].scope,
                    )
                    for row in cluster:
                        self.store.archive(row.id)
                    report["consolidated_groups"] += 1
            report["archived"] = self.store.enforce_capacity(scopes=scopes)
            report["stats"] = self.store.stats(scopes=scopes)
        return report

    # ---------- management ----------

    def add_manual(
        self,
        content: str,
        type: str = "general",
        importance: float = 8.0,
        scope: str = GLOBAL_SCOPE,
    ) -> int:
        content = redact_secrets(content)
        vecs = self._embed([content])
        with self._lock:
            return self.store.add(
                content,
                type=type,
                importance=importance,
                embedding=vecs[0] if vecs else None,
                embedding_model=self.cfg.memory.embedding_model if vecs else None,
                source_session=None,
                scope=scope,
            )

    def delete(self, memory_id: int) -> bool:
        with self._lock:
            return self.store.delete(memory_id)

    def archive(self, memory_id: int) -> bool:
        with self._lock:
            return self.store.archive(memory_id)

    def restore(self, memory_id: int) -> bool:
        with self._lock:
            return self.store.restore(memory_id)

    def list_memories(
        self,
        limit: int = 200,
        scopes: tuple[str, ...] | list[str] | None = None,
    ) -> list[dict]:
        with self._lock:
            return [r.to_dict() for r in self.store.list_all(limit, scopes=scopes)]

    def stats(self, scopes: tuple[str, ...] | list[str] | None = None) -> dict:
        with self._lock:
            stats = self.store.stats(scopes=scopes)
        stats["embedding_available"] = self.embedding_available
        stats["embedding_model"] = self.cfg.memory.embedding_model
        stats["capacity"] = self.cfg.memory.capacity
        return stats


__all__ = [
    "MemoryService",
    "MemoryStore",
]
