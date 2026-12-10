"""usage mixin for SessionStore (behaviour unchanged)."""

from __future__ import annotations

import json
import time

from spark.adapters.storage.sqlite._surface import StoreMixinSurface


class UsageMixin(StoreMixinSurface):
    """Methods extracted from SessionStore; relies on the store connection/lock."""

    def append_turn_metric(self, session_id: str, data: dict) -> None:
        """Persist one turn's local latency snapshot; never upload it."""
        payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        with self._lock:
            self._conn.execute(
                "INSERT INTO turn_metrics (session_id, data_json, created_at) VALUES (?, ?, ?)",
                (session_id, payload, int(time.time())),
            )
            self._conn.commit()


    def list_turn_metrics(self, session_id: str, limit: int = 50) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                """SELECT id, data_json, created_at FROM turn_metrics
                   WHERE session_id = ? ORDER BY id DESC LIMIT ?""",
                (session_id, max(1, int(limit))),
            ).fetchall()
        out = []
        for row in rows:
            try:
                data = json.loads(row["data_json"])
            except (TypeError, ValueError):
                data = {}
            out.append({"id": row["id"], "created_at": row["created_at"], "metrics": data})
        return out


    def append_token_usage(
        self,
        session_id: str,
        message_id: int | None,
        input_tokens: int,
        output_tokens: int,
        reasoning_tokens: int = 0,
        source: str = "estimated",
        *,
        model: str = "",
        provider: str = "",
        cache_read_tokens: int = 0,
        cache_write_tokens: int = 0,
        cost_usd: float | None = None,
        profile_id: str = "",
        fallback_from: str = "",
        latency_ms: int = 0,
        ttft_ms: int = 0,
        effort: str = "",
        effort_reason: str = "",
    ) -> None:
        """Record one LLM call's token spend and (when priced) its USD cost."""
        now = int(time.time())
        input_tokens = int(input_tokens)
        output_tokens = int(output_tokens)
        reasoning_tokens = int(reasoning_tokens)
        cache_read_tokens = int(cache_read_tokens)
        cache_write_tokens = int(cache_write_tokens)
        latency_ms = max(0, int(latency_ms))
        ttft_ms = max(0, int(ttft_ms))
        total = input_tokens + output_tokens + reasoning_tokens
        if cost_usd is None and model:
            cost_usd = self._estimate_cost(
                model,
                {
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                    "cache_read_tokens": cache_read_tokens,
                    "cache_write_tokens": cache_write_tokens,
                },
            )
        with self._lock:
            self._conn.execute(
                """INSERT INTO token_usage
                   (session_id, message_id, input_tokens, output_tokens, reasoning_tokens,
                    cache_read_tokens, cache_write_tokens, total_tokens, cost_usd, model,
                    provider, profile_id, fallback_from, latency_ms, ttft_ms, effort,
                    effort_reason, source, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    session_id,
                    message_id,
                    input_tokens,
                    output_tokens,
                    reasoning_tokens,
                    cache_read_tokens,
                    cache_write_tokens,
                    total,
                    cost_usd,
                    model,
                    provider,
                    str(profile_id or ""),
                    str(fallback_from or ""),
                    latency_ms,
                    ttft_ms,
                    str(effort or ""),
                    str(effort_reason or ""),
                    source,
                    now,
                ),
            )
            self._conn.commit()


    def session_token_usage(self, session_id: str, model: str | None = None) -> dict:
        """Aggregated token spend for a session, plus estimated cost when known.

        Cost is derived from the models.dev catalog; an unknown model (a local
        Ollama model, a private deployment) yields ``cost_usd=None`` rather than
        a misleading zero.
        """
        with self._lock:
            row = self._conn.execute(
                """SELECT COALESCE(SUM(input_tokens), 0) AS input_tokens,
                          COALESCE(SUM(output_tokens), 0) AS output_tokens,
                          COALESCE(SUM(reasoning_tokens), 0) AS reasoning_tokens,
                          COALESCE(SUM(cache_read_tokens), 0) AS cache_read_tokens,
                          COALESCE(SUM(cache_write_tokens), 0) AS cache_write_tokens,
                          COALESCE(SUM(total_tokens), 0) AS total_tokens,
                          COALESCE(SUM(cost_usd), 0.0) AS cost_usd,
                          COUNT(*) AS calls,
                          COUNT(cost_usd) AS priced_calls
                   FROM token_usage WHERE session_id = ?""",
                (session_id,),
            ).fetchone()
            usage = dict(row) if row else {
                "input_tokens": 0,
                "output_tokens": 0,
                "reasoning_tokens": 0,
                "cache_read_tokens": 0,
                "cache_write_tokens": 0,
                "total_tokens": 0,
                "cost_usd": 0.0,
                "calls": 0,
                "priced_calls": 0,
            }
        priced = int(usage.pop("priced_calls", 0) or 0)
        calls = int(usage.get("calls") or 0)
        # Older rows have no per-call model/cost. Fall back to the caller's
        # model for those, but keep the new per-row sum when every call is priced.
        if calls and priced == calls:
            usage["cost_usd"] = round(float(usage.get("cost_usd") or 0.0), 6)
        else:
            usage["cost_usd"] = self._estimate_cost(model, usage) if model else None
        input_tokens = int(usage.get("input_tokens") or 0)
        cache_read = int(usage.get("cache_read_tokens") or 0)
        usage["cache_hit_rate"] = (
            round(cache_read / input_tokens, 4) if input_tokens else 0.0
        )
        usage["cache_savings_tokens"] = cache_read
        return usage


    def session_usage_by_model(self, session_id: str) -> list[dict]:
        """Per-model cost breakdown for the cost panel; newest rows first."""
        with self._lock:
            rows = self._conn.execute(
                """SELECT COALESCE(NULLIF(model, ''), 'unknown') AS model,
                          COALESCE(NULLIF(provider, ''), '') AS provider,
                          COUNT(*) AS calls,
                          COALESCE(SUM(input_tokens), 0) AS input_tokens,
                          COALESCE(SUM(output_tokens), 0) AS output_tokens,
                          COALESCE(SUM(reasoning_tokens), 0) AS reasoning_tokens,
                          COALESCE(SUM(cache_read_tokens), 0) AS cache_read_tokens,
                          COALESCE(SUM(cache_write_tokens), 0) AS cache_write_tokens,
                          COALESCE(SUM(total_tokens), 0) AS total_tokens,
                          COALESCE(SUM(cost_usd), 0.0) AS cost_usd,
                          COUNT(cost_usd) AS priced_calls
                   FROM token_usage WHERE session_id = ?
                   GROUP BY model, provider ORDER BY MAX(created_at) DESC""",
                (session_id,),
            ).fetchall()
        result: list[dict] = []
        for row in rows:
            item = dict(row)
            item["cost_usd"] = (
                round(float(item.get("cost_usd") or 0.0), 6)
                if int(item.get("priced_calls") or 0) > 0
                else None
            )
            item.pop("priced_calls", None)
            result.append(item)
        return result


    def session_usage_by_profile(self, session_id: str) -> list[dict]:
        """Per-profile token/cost rollup, including a local latency p95.

        Rows written before v10 have an empty ``profile_id``: keep them under
        ``unknown`` instead of silently dropping already-spent budget.
        """
        with self._lock:
            rows = self._conn.execute(
                """SELECT COALESCE(NULLIF(profile_id, ''), 'unknown') AS profile_id,
                          COUNT(*) AS calls,
                          COALESCE(SUM(input_tokens), 0) AS input_tokens,
                          COALESCE(SUM(output_tokens), 0) AS output_tokens,
                          COALESCE(SUM(reasoning_tokens), 0) AS reasoning_tokens,
                          COALESCE(SUM(cache_read_tokens), 0) AS cache_read_tokens,
                          COALESCE(SUM(cache_write_tokens), 0) AS cache_write_tokens,
                          COALESCE(SUM(total_tokens), 0) AS total_tokens,
                          COALESCE(SUM(cost_usd), 0.0) AS cost_usd,
                          COUNT(cost_usd) AS priced_calls,
                          COALESCE(AVG(latency_ms), 0) AS avg_latency_ms,
                          COALESCE(MAX(latency_ms), 0) AS max_latency_ms
                   FROM token_usage WHERE session_id = ?
                   GROUP BY profile_id ORDER BY MAX(created_at) DESC""",
                (session_id,),
            ).fetchall()
            latency_rows = self._conn.execute(
                """SELECT COALESCE(NULLIF(profile_id, ''), 'unknown') AS profile_id,
                          latency_ms FROM token_usage
                   WHERE session_id = ? AND latency_ms > 0""",
                (session_id,),
            ).fetchall()
        latencies: dict[str, list[int]] = {}
        for row in latency_rows:
            latencies.setdefault(str(row["profile_id"]), []).append(int(row["latency_ms"]))
        result: list[dict] = []
        for row in rows:
            item = dict(row)
            item["cost_usd"] = (
                round(float(item.get("cost_usd") or 0.0), 6)
                if int(item.get("priced_calls") or 0) > 0
                else None
            )
            item.pop("priced_calls", None)
            values = latencies.get(str(item["profile_id"]), [])
            if values:
                ordered = sorted(values)
                # Nearest-rank p95: small samples still get a real observed value.
                index = max(0, min(len(ordered) - 1, int(round(0.95 * (len(ordered) - 1)))))
                item["p95_latency_ms"] = ordered[index]
            else:
                item["p95_latency_ms"] = 0
            result.append(item)
        return result


    def recent_model_calls(self, limit: int = 2000) -> list[dict]:
        """Newest-first call rows for the local model scoreboard.

        Only aggregate fields leave this method; prompt text never enters the
        token_usage table in the first place.
        """
        with self._lock:
            rows = self._conn.execute(
                """SELECT model, provider, latency_ms, ttft_ms, total_tokens,
                          cost_usd, created_at
                   FROM token_usage WHERE model != ''
                   ORDER BY id DESC LIMIT ?""",
                (max(1, int(limit)),),
            ).fetchall()
        return [dict(row) for row in rows]


    def last_model_call(self, session_id: str) -> dict | None:
        """Latest persisted real call metadata for the runtime receipt."""
        with self._lock:
            row = self._conn.execute(
                """SELECT model, provider, profile_id, fallback_from, latency_ms,
                          input_tokens, output_tokens, reasoning_tokens,
                          cache_read_tokens, cache_write_tokens, total_tokens,
                          cost_usd, effort, effort_reason, created_at
                   FROM token_usage WHERE session_id = ? ORDER BY id DESC LIMIT 1""",
                (session_id,),
            ).fetchone()
        return dict(row) if row else None


    @staticmethod
    def _estimate_cost(model: str | None, usage: dict) -> float | None:
        """Best-effort USD estimate; None when the catalog has no price."""
        if not model:
            return None
        try:
            from spark.config import default_home
            from spark.model_catalog import _FALLBACK_SNAPSHOT, _load_cache, estimate_cost, lookup

            # Never hit the network from a status read: prefer the on-disk cache,
            # and fall back to the bundled snapshot. A missing price simply
            # yields None; a status call must not add a 20 s HTTP timeout.
            catalog = _load_cache(default_home()) or _FALLBACK_SNAPSHOT
            provider = model.split("/", 1)[0] if "/" in model else ""
            bare_model = model.split("/", 1)[1] if "/" in model else model
            entry = lookup(catalog, provider, bare_model) if provider else None
            if entry is None:
                # Bare model names (deepseek-chat) are listed under their vendor
                # entry; search every provider for an exact model id.
                for vendor, data in (catalog or {}).items():
                    if bare_model in (data.get("models") or {}):
                        provider = vendor
                        break
            return estimate_cost(
                catalog,
                provider,
                bare_model,
                int(usage.get("input_tokens") or 0),
                int(usage.get("output_tokens") or 0),
                cache_read_tokens=int(usage.get("cache_read_tokens") or 0),
                cache_write_tokens=int(usage.get("cache_write_tokens") or 0),
            )
        except Exception:
            return None

