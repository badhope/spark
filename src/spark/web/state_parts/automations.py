"""SparkWebState automations methods."""

from __future__ import annotations

from spark.web.state_base import (
    WebApprover,
    logger,
)
from spark.web.state_parts._surface import StateMixinSurface


class AutomationsMixin(StateMixinSurface):
    """Extracted methods; behaviour unchanged."""

    def run_due_automations(self) -> list[dict]:
        """执行到期的定时任务；返回本轮结果摘要。

        每个无人值守任务使用独立的 ``SessionRuntime``：不再临时改
        ``self.session_id`` 欺骗当前 loop，也不会和用户正在跑的会话抢同一个
        turn_lock。调度线程拿不到该 runtime 的锁就跳过本拍。
        """
        results: list[dict] = []
        for task in self.automations.run_due():
            aid = str(task.get("id") or "")
            if not aid:
                continue
            runtime = None
            acquired = False
            try:
                session_id = self.store.create_session(
                    self.workdir,
                    self.cfg.provider.model,
                    title=f"[auto] {task.get('name') or aid}",
                    model_profile_id=self.cfg.active_profile_id,
                )
                runtime = self.get_runtime(session_id)
                if runtime is None:
                    self.store.mark_automation_result(
                        aid, status="failed", error="runtime unavailable"
                    )
                    results.append({"id": aid, "status": "failed"})
                    continue
                if self.cfg.agent.approval == "full-auto":
                    runtime.approver = None
                elif runtime.approver is None:
                    runtime.approver = WebApprover()
                runtime.loop = self._build_loop(runtime)
                if not runtime.turn_lock.acquire(blocking=False):
                    self.store.mark_automation_result(
                        aid, status="skipped (agent busy)", skipped=True
                    )
                    results.append({"id": aid, "status": "skipped"})
                    continue
                acquired = True
                try:
                    events = list(
                        runtime.loop.iter_turn_sync(str(task.get("prompt") or ""))
                    )
                finally:
                    runtime.turn_lock.release()
                    acquired = False
                text = ""
                for event in events:
                    if getattr(event, "type", "") == "turn_end":
                        text = (getattr(event, "text", "") or "")[:200]
                    elif getattr(event, "type", "") == "turn_error":
                        text = f"error: {getattr(event, 'text', '')}"[:200]
                self.store.mark_automation_result(
                    aid, status="ok", session_id=session_id
                )
                results.append({"id": aid, "status": "ok", "summary": text})
            except Exception as exc:  # aqg: top-level boundary
                logger.warning("automation %s failed", aid, exc_info=True)
                self.store.mark_automation_result(
                    aid, status="failed", error=str(exc)
                )
                results.append({"id": aid, "status": "failed"})
                if acquired and runtime is not None:
                    runtime.turn_lock.release()
                    acquired = False
        return results

