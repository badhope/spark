"""SparkWebState queue methods."""

from __future__ import annotations

import math
import time
from pathlib import Path
from typing import Any, cast

from spark.task_queue import QueueOutcome
from spark.web.state_base import (
    WebApprover,
    _QueuedAutopilotSpec,
    logger,
)
from spark.web.state_parts._surface import StateMixinSurface


class QueueMixin(StateMixinSurface):
    """Extracted methods; behaviour unchanged."""

    def _queue_is_busy(self) -> bool:
        """A queued prompt must not compete with any live turn."""
        if self._current_runtime is not None and self._current_runtime.busy:
            return True
        return any(
            runtime.busy
            for runtime in self._runtimes.values()
            if runtime.origin != "queue"
        )


    def _queued_session_cost(self, session_id: str) -> float:
        """Estimated USD for a queue session; unpriced providers report 0.

        The cap is a throttle, not a bill: token_usage stores the public-price
        estimate (or 0 when no price table entry exists), and the UI labels it
        accordingly. Never pretend an unpriced local model cost money.
        """
        try:
            usage = self.store.session_token_usage(session_id)
            return round(float(usage.get("cost_usd") or 0.0), 6)
        except Exception:
            logger.debug("queue cost lookup failed", exc_info=True)
            return 0.0


    def _queued_agent_target(self, task: dict) -> tuple[str, Path] | QueueOutcome:
        prompt = str(task.get("prompt") or "").strip()
        if not prompt:
            return QueueOutcome(status="failed", error="empty prompt")
        workdir = Path(str(task.get("workdir") or self.workdir))
        if workdir.resolve() != Path(self.workdir).resolve():
            return QueueOutcome(
                status="blocked",
                error=f"queue task workdir {workdir} != server workdir {self.workdir}",
            )
        return prompt, workdir


    def _prepare_queued_runtime(
        self, task: dict, workdir: Path
    ) -> tuple[str, Any] | QueueOutcome:
        session_id = self.store.create_session(
            workdir,
            self.cfg.provider.model,
            title=str(task.get("title") or "[queue] task")[:120],
            model_profile_id=self.cfg.active_profile_id,
        )
        runtime = self.get_runtime(session_id)
        if runtime is None:
            self._discard_queued_session(session_id)
            return QueueOutcome(
                status="failed", error="runtime unavailable", session_id=session_id
            )
        runtime.origin = "queue"
        runtime.loop = self._build_loop(runtime)
        if self._effective_approval(runtime.loop) == "full-auto":
            runtime.approver = None
        elif runtime.approver is None:
            runtime.approver = WebApprover()
        return session_id, runtime


    def _discard_queued_session(self, session_id: str) -> None:
        """Drop a queue-only session that never got to run a turn."""
        try:
            self.drop_runtime(session_id)
            self.store.delete_session(session_id)
        except Exception:
            logger.debug("discard queued session failed", exc_info=True)


    @staticmethod
    def _collect_queued_turn(events: list[Any]) -> tuple[str, bool]:
        text = ""
        failed = False
        for event in events:
            kind = getattr(event, "type", "")
            if kind == "turn_end":
                text = (getattr(event, "text", "") or "")[:500]
            elif kind == "turn_error":
                failed = True
                text = (getattr(event, "text", "") or "turn failed")[:500]
        return text, failed


    def _record_queued_delivery(
        self,
        task: dict,
        session_id: str,
        workdir: Path,
        text: str,
        failed: bool,
    ) -> None:
        try:
            from spark.workbench import build_delivery

            build_delivery(
                self.store,
                session_id,
                self.cfg,
                task_id=str(task.get("id") or ""),
                title=str(task.get("title") or task.get("prompt") or "Queued task")[:120],
                status="rejected" if failed else "review",
                summary=text,
                workdir=str(workdir),
            )
        except Exception:
            logger.debug("queue delivery ledger write failed", exc_info=True)


    def _run_queued_task(self, task: dict) -> QueueOutcome:
        """Execute one queue row in its own session, never the user's current one."""
        if str(task.get("kind") or "agent") == "autopilot":
            return self._run_queued_autopilot(task)
        target = self._queued_agent_target(task)
        if isinstance(target, QueueOutcome):
            return target
        prompt, workdir = target
        prepared = self._prepare_queued_runtime(task, workdir)
        if isinstance(prepared, QueueOutcome):
            return prepared
        session_id, runtime = prepared
        if not runtime.turn_lock.acquire(blocking=False):
            self._discard_queued_session(session_id)
            return QueueOutcome(status="requeue", error="agent busy")
        timeout_sec = int(task.get("_timeout_sec") or 0)
        try:
            events = list(
                runtime.loop.iter_turn_sync(
                    prompt,
                    timeout_sec=timeout_sec if timeout_sec > 0 else None,
                )
            )
        except TimeoutError as exc:
            return QueueOutcome(
                status="requeue",
                error=str(exc) or f"queue task exceeded {timeout_sec}s",
                session_id=session_id,
                cost_usd=self._queued_session_cost(session_id),
            )
        finally:
            runtime.turn_lock.release()
        text, failed = self._collect_queued_turn(events)
        self._record_queued_delivery(task, session_id, workdir, text, failed)
        cost_usd = self._queued_session_cost(session_id)
        if failed:
            return QueueOutcome(
                status="failed", error=text, session_id=session_id, cost_usd=cost_usd
            )
        return QueueOutcome(
            status="ok", summary=text, session_id=session_id, cost_usd=cost_usd
        )


    @staticmethod
    def _queued_autopilot_limits(options: dict[str, Any]) -> dict[str, Any] | QueueOutcome:
        from spark.autopilot import AutopilotLimits

        try:
            raw_cost = float(options.get("max_cost_usd") or 0.0)
            if not math.isfinite(raw_cost):
                return QueueOutcome(
                    status="blocked", error="max_cost_usd must be a finite number"
                )
            limits = AutopilotLimits(
                max_turns=int(options.get("max_turns") or 8),
                turn_timeout_sec=int(options.get("turn_timeout_sec") or 900),
                task_timeout_sec=int(options.get("task_timeout_sec") or 3600),
                max_cost_usd=raw_cost,
            ).normalized()
            test_timeout = max(
                30, min(int(options.get("test_timeout_sec") or 1800), 7200)
            )
        except (TypeError, ValueError):
            return QueueOutcome(status="blocked", error="invalid autopilot limits")
        if not math.isfinite(limits.max_cost_usd):
            return QueueOutcome(
                status="blocked", error="max_cost_usd must be a finite number"
            )
        return {"limits": limits, "test_timeout": test_timeout}


    @staticmethod
    def _queued_autopilot_state_path(
        workdir: Path, raw_state: str, task_id: str
    ) -> Path | QueueOutcome:
        """Keep the ledger inside .spark/autopilot and accept a filename only."""
        if raw_state:
            candidate = Path(raw_state)
            if candidate.is_absolute() or candidate.name != raw_state:
                return QueueOutcome(
                    status="blocked",
                    error="state_path must be a filename under .spark/autopilot",
                )
            filename = candidate.name
        else:
            safe_id = "".join(
                ch for ch in task_id if ch.isalnum() or ch in "-_"
            )[:80] or "task"
            filename = f"queue-{safe_id}.json"
        if not filename.endswith(".json"):
            return QueueOutcome(
                status="blocked", error="state_path must end with .json"
            )
        try:
            root = (workdir / ".spark" / "autopilot").resolve()
            state_path = (root / filename).resolve()
            # Resolve the whole chain, then compare with the real workdir. A
            # symlinked .spark/autopilot pointing outside must not pass just
            # because both the root and the target resolve to the same place.
            state_path.relative_to(Path(workdir).resolve())
        except (OSError, ValueError):
            return QueueOutcome(
                status="blocked", error="state_path escapes the workspace"
            )
        return state_path


    def _queued_autopilot_spec(
        self, task: dict
    ) -> _QueuedAutopilotSpec | QueueOutcome:
        """Validate a queue row before any session, ledger or thread is touched."""
        task_id = str(task.get("id") or "")
        prompt = str(task.get("prompt") or "").strip()
        if not prompt:
            return QueueOutcome(status="failed", error="empty requirement")
        workdir = Path(str(task.get("workdir") or self.workdir))
        if workdir.resolve() != Path(self.workdir).resolve():
            return QueueOutcome(
                status="blocked",
                error=f"queue task workdir {workdir} != server workdir {self.workdir}",
            )
        raw_options = task.get("options")
        options: dict[str, Any] = (
            cast(dict[str, Any], raw_options)
            if isinstance(raw_options, dict)
            else {}
        )
        parsed = self._queued_autopilot_limits(options)
        if isinstance(parsed, QueueOutcome):
            return parsed
        state_path = self._queued_autopilot_state_path(
            workdir, str(options.get("state_path") or "").strip(), task_id
        )
        if isinstance(state_path, QueueOutcome):
            return state_path
        return _QueuedAutopilotSpec(
            task_id=task_id,
            prompt=prompt,
            workdir=workdir,
            limits=parsed["limits"],
            state_path=state_path,
            test_timeout_sec=int(parsed["test_timeout"]),
        )


    def _load_queued_autopilot_state(
        self, spec: _QueuedAutopilotSpec, task: dict
    ) -> tuple[Any | None, QueueOutcome | None]:
        """Read an existing ledger and decide resume / retry / terminal early exit."""
        import json as _json
        import uuid as _uuid

        from spark.autopilot import AutopilotState

        if not spec.state_path.exists():
            return None, None
        try:
            state = AutopilotState.from_dict(
                _json.loads(spec.state_path.read_text(encoding="utf-8"))
            )
        except (OSError, ValueError, TypeError) as exc:
            return None, QueueOutcome(
                status="blocked", error=f"cannot read autopilot state: {exc}"
            )
        if state.status == "passed":
            return None, QueueOutcome(
                status="ok",
                summary=f"autopilot already passed ({state.turn} turns)",
                session_id=state.session_id,
                cost_usd=round(float(state.total_cost_usd or 0.0), 6),
            )
        if state.status not in {"failed", "blocked"}:
            return state, None
        try:
            attempts = int(task.get("attempts") or 1)
        except (TypeError, ValueError):
            attempts = 1
        if attempts <= 1:
            return None, QueueOutcome(
                status="failed",
                error=state.last_error or f"autopilot {state.status}",
                session_id=state.session_id,
                cost_usd=round(float(state.total_cost_usd or 0.0), 6),
            )
        # The queue is retrying this row. Preserve the failed ledger for
        # diagnosis and start a fresh attempt; never overwrite an earlier
        # archive when two retries land on the same attempt number.
        archive = spec.state_path.with_name(
            f"{spec.state_path.stem}.attempt{attempts - 1}{spec.state_path.suffix}"
        )
        if archive.exists():
            archive = spec.state_path.with_name(
                f"{spec.state_path.stem}.attempt{attempts - 1}-{_uuid.uuid4().hex[:8]}"
                f"{spec.state_path.suffix}"
            )
        try:
            spec.state_path.replace(archive)
        except OSError as exc:
            return None, QueueOutcome(
                status="blocked",
                error=f"cannot archive failed autopilot state: {exc}",
            )
        return None, None


    def _prepare_queued_autopilot_state(
        self, spec: _QueuedAutopilotSpec, state: Any | None
    ) -> tuple[Any | None, QueueOutcome | None]:
        """Create a fresh ledger or validate the session before resuming one."""
        from spark.autopilot import new_state

        if state is None:
            session_id = self.store.create_session(
                spec.workdir,
                self.cfg.provider.model,
                title=f"autopilot: {spec.prompt[:60]}",
                model_profile_id=self.cfg.active_profile_id,
            )
            fresh = new_state(
                run_id=spec.task_id or session_id,
                session_id=session_id,
                workdir=spec.workdir,
                requirement=spec.prompt,
            )
            try:
                # Persist the session before waiting on the turn lock. If the
                # queue requeues because another turn is busy, the next attempt
                # resumes this session instead of leaking a new one per retry.
                fresh.save(spec.state_path)
            except OSError as exc:
                self.store.delete_session(session_id)
                return None, QueueOutcome(
                    status="blocked", error=f"cannot write autopilot state: {exc}"
                )
            return fresh, None
        if not state.session_id or not self.store.get_session(state.session_id):
            return None, QueueOutcome(
                status="blocked",
                error="autopilot state points to a missing session",
            )
        state.prepare_resume()
        state.started_at = time.time()
        try:
            state.save(spec.state_path)
        except OSError as exc:
            return None, QueueOutcome(
                status="blocked", error=f"cannot persist autopilot resume: {exc}"
            )
        return state, None


    def _execute_queued_autopilot(
        self, spec: _QueuedAutopilotSpec, state: Any
    ) -> tuple[Any | None, QueueOutcome | None]:
        """Run the real AutopilotRunner under the session turn lock."""
        from spark.autopilot import (
            AutopilotRunner,
            make_agent_turn_runner,
            make_git_diff_probe,
            make_test_verifier,
        )

        session_id = state.session_id
        runtime = self.get_runtime(session_id)
        if runtime is None:
            return None, QueueOutcome(
                status="failed", error="runtime unavailable", session_id=session_id
            )
        runtime.origin = "queue"
        runtime.approver = None  # Autopilot is always full-auto.
        runtime.loop = self._build_loop(runtime)
        if not runtime.turn_lock.acquire(blocking=False):
            return None, QueueOutcome(
                status="requeue", error="agent busy", session_id=session_id
            )
        try:
            runner = AutopilotRunner(
                state,
                turn_runner=make_agent_turn_runner(
                    runtime.loop, timeout_sec=spec.limits.turn_timeout_sec
                ),
                verifier=make_test_verifier(
                    self.sandbox, timeout_sec=spec.test_timeout_sec
                ),
                diff_probe=make_git_diff_probe(spec.workdir),
                limits=spec.limits,
                state_path=spec.state_path,
            )
            result = runner.run()
        except Exception as exc:  # aqg: top-level boundary
            logger.warning("queued autopilot %s crashed", spec.task_id, exc_info=True)
            return None, QueueOutcome(
                status="failed",
                error=f"{type(exc).__name__}: {exc}",
                session_id=session_id,
                cost_usd=round(float(state.total_cost_usd or 0.0), 6),
            )
        finally:
            runtime.turn_lock.release()
        return result, None


    def _finish_queued_autopilot(
        self, spec: _QueuedAutopilotSpec, task: dict, result: Any
    ) -> QueueOutcome:
        """Write the delivery receipt and map the runner result to queue state."""
        from spark.workbench import build_delivery

        session_id = result.session_id
        cost = round(float(result.total_cost_usd or 0.0), 6)
        summary = (
            f"autopilot {result.status}: {result.last_error or 'done'}; "
            f"turns={result.turn}, tests={'PASS' if result.last_test_ok else 'FAIL'}"
        )[:500]
        try:
            build_delivery(
                self.store,
                session_id,
                self.cfg,
                task_id=spec.task_id,
                title=str(task.get("title") or spec.prompt or "Autopilot task")[:120],
                status="review" if result.status == "passed" else "rejected",
                summary=summary,
                workdir=str(spec.workdir),
            )
        except Exception:
            logger.debug("queue autopilot delivery write failed", exc_info=True)
        queue_status = (
            "ok" if result.status == "passed"
            else "blocked" if result.status == "blocked"
            else "failed"
        )
        return QueueOutcome(
            status=queue_status,
            summary=summary if queue_status == "ok" else "",
            error="" if queue_status == "ok" else (result.last_error or summary),
            session_id=session_id,
            cost_usd=cost,
        )


    def _run_queued_autopilot(self, task: dict) -> QueueOutcome:
        """Run one queued Autopilot job, resuming a crashed attempt in place.

        The queue row carries the requirement and limits; the run ledger lives
        under ``.spark/autopilot`` so a process crash can be resumed by the next
        queue worker. A terminal failure is retried by starting a fresh ledger
        only after the queue's own attempt counter advances; a normal first
        attempt keeps its ledger for diagnosis.
        """
        spec = self._queued_autopilot_spec(task)
        if isinstance(spec, QueueOutcome):
            return spec
        state, failure = self._load_queued_autopilot_state(spec, task)
        if failure is not None:
            return failure
        state, failure = self._prepare_queued_autopilot_state(spec, state)
        if failure is not None:
            return failure
        assert state is not None
        result, failure = self._execute_queued_autopilot(spec, state)
        if failure is not None:
            return failure
        assert result is not None
        return self._finish_queued_autopilot(spec, task, result)

