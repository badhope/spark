"""A2A (Agent2Agent) protocol server backed by the official ``a2a-sdk``.

Spark exposes itself as an A2A Server for other agent orchestrators. The
protocol layer — Agent Card, JSON-RPC envelopes, task store, SSE framing and
v0.3 compatibility — is owned by ``a2a-sdk``; this module only adapts an A2A
request to a Spark ``AgentLoop`` turn and publishes the turn's text back as
A2A artifacts.

Transport: Starlette routes served by uvicorn. The server binds its socket
before starting uvicorn so ``port=0`` can still report the real Agent Card URL.

Install the optional protocol stack with::

    pip install "spark-agent[a2a]"

Security default: listen on 127.0.0.1 only. Approval is explicit in the CLI
(``full-auto`` for unattended use, same semantics as ``spark web``).
"""

from __future__ import annotations

import logging
import socket
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator

from spark.config import SparkConfig

logger = logging.getLogger(__name__)

try:
    from a2a.server.agent_execution import AgentExecutor as _AgentExecutor
except ImportError:  # pragma: no cover - optional dependency

    class _AgentExecutor:  # type: ignore[no-redef]
        """Fallback base so the module can be imported without the a2a extra."""


# Re-exported for callers and docs; the SDK also accepts v0.3 on the same
# endpoint when ``enable_v0_3_compat=True``.
A2A_PROTOCOL_VERSION = "1.0"
_LEGACY_PROTOCOL_VERSION = "0.3.0"

# contextId → 会话的 LRU 上限：A2A 客户端可能为每个上下文开新会话，
# 不设上限的服务器等于一个无界内存泄漏。
_MAX_CONTEXTS = 64


def _require_sdk() -> None:
    try:
        import a2a  # noqa: F401
    except ImportError as exc:  # pragma: no cover - optional dependency
        raise ImportError(
            'A2A support requires the optional "a2a" extra: pip install "spark-agent[a2a]"'
        ) from exc


class A2AState:
    """Process-local contextId → AgentLoop registry.

    A2A tasks are stored by the SDK's TaskStore; this class only owns the
    long-lived coding sessions so the same contextId keeps its conversation.
    """

    def __init__(self, workdir: Path, cfg: SparkConfig) -> None:
        self._workdir = workdir
        self._cfg = cfg
        self._loops: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()
        self._closed = False

    def session_for(self, context_id: str) -> Any:
        """Return the AgentLoop for *context_id*, creating it on first use."""
        with self._lock:
            entry = self._loops.get(context_id)
            if entry is not None:
                self._loops.pop(context_id)
                self._loops[context_id] = entry
                return entry["loop"]
            while len(self._loops) >= _MAX_CONTEXTS:
                oldest_context, oldest = next(iter(self._loops.items()))
                del self._loops[oldest_context]
                try:
                    oldest["store"].close()
                except Exception:  # noqa: BLE001 - cleanup must not block new sessions
                    logger.debug("关闭最旧 A2A 会话失败", exc_info=True)

            from spark.config import default_home
            from spark.core.loop import AgentLoop
            from spark.providers.factory import create_provider
            from spark.sandbox import WorkdirSandbox
            from spark.store import SessionStore
            from spark.tools.registry import ToolContext, ToolRegistry

            store = SessionStore(default_home() / "sessions.db")
            session_id = store.create_session(self._workdir, self._cfg.provider.model)
            provider = create_provider(self._cfg)
            sandbox = WorkdirSandbox(self._workdir, self._cfg)
            registry = ToolRegistry(ToolContext(sandbox=sandbox, config=self._cfg))
            loop = AgentLoop(
                workdir=self._workdir,
                cfg=self._cfg,
                provider=provider,
                registry=registry,
                store=store,
                session_id=session_id,
            )
            self._loops[context_id] = {"loop": loop, "store": store}
            return loop

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            entries = list(self._loops.values())
            self._loops.clear()
        for entry in entries:
            try:
                entry["store"].close()
            except Exception:  # noqa: BLE001
                pass


class SparkAgentExecutor(_AgentExecutor):
    """A2A ``AgentExecutor`` adapter around one Spark turn."""

    def __init__(self, state: A2AState) -> None:
        _require_sdk()
        self.state = state

    async def execute(self, context: Any, event_queue: Any) -> None:
        from a2a.server.tasks import TaskUpdater
        from a2a.types import Part, Task, TaskState, TaskStatus
        from a2a.utils.errors import InvalidParamsError

        prompt = (context.get_user_input() or "").strip()
        if not prompt:
            raise InvalidParamsError(message="message needs a text part")

        task_id = context.task_id or "task"
        context_id = context.context_id or "default"
        artifact_id = f"{task_id}-out"

        # A2A event consumers require the Task object before any status/artifact
        # update. The SDK's TaskUpdater intentionally starts at the status layer.
        await event_queue.enqueue_event(
            Task(
                id=task_id,
                context_id=context_id,
                status=TaskStatus(state=TaskState.TASK_STATE_SUBMITTED),
            )
        )
        updater = TaskUpdater(event_queue, task_id, context_id)
        await updater.start_work()

        text_parts: list[str] = []
        emitted = 0
        failed = False
        try:
            loop = self.state.session_for(context_id)
            async for event in loop.iter_turn(prompt):
                chunk = ""
                if event.type == "text_delta" and event.text:
                    chunk = event.text
                elif event.type == "turn_error":
                    chunk = f"\n[error] {event.text}"
                    failed = True
                if chunk:
                    await updater.add_artifact(
                        [Part(text=chunk)],
                        artifact_id=artifact_id,
                        append=emitted > 0,
                        last_chunk=False,
                    )
                    text_parts.append(chunk)
                    emitted += 1
        except Exception:  # noqa: BLE001 - any failure becomes a failed task
            logger.warning("A2A turn 执行失败", exc_info=True)
            failed = True

        output = "".join(text_parts).strip()
        if output:
            # 终帧用全量替换（append=False, last_chunk=True）：客户端增量渲染
            # 之后收到权威全文，无需担心分块边界。
            await updater.add_artifact(
                [Part(text=output)],
                artifact_id=artifact_id,
                append=False,
                last_chunk=True,
            )
        if failed:
            await updater.failed()
        else:
            await updater.complete()

    async def cancel(self, context: Any, event_queue: Any) -> None:
        from a2a.server.tasks import TaskUpdater

        updater = TaskUpdater(
            event_queue,
            context.task_id or "task",
            context.context_id or "default",
        )
        await updater.cancel()


def _spark_version() -> str:
    from importlib.metadata import PackageNotFoundError, version

    try:
        return version("spark-agent")
    except PackageNotFoundError:
        from spark import __version__

        return __version__ or "development build"


def legacy_agent_card(cfg: SparkConfig, url: str) -> dict:
    """Pre-v1 A2A Agent Card kept for ``/agent.json`` clients."""
    del cfg  # kept in signature for callers that build the card from config
    return {
        "name": "spark",
        "description": (
            "Spark — browser-native, cross-platform AI coding application "
            "with auditable approval, sandboxing and rollback. "
            "Bring any OpenAI-compatible endpoint."
        ),
        "url": url,
        "version": _spark_version(),
        "protocolVersion": _LEGACY_PROTOCOL_VERSION,
        "capabilities": {"streaming": True, "pushNotifications": False},
        "defaultInputModes": ["text/plain"],
        "defaultOutputModes": ["text/plain"],
        "skills": [
            {
                "id": "coding",
                "name": "coding agent",
                "description": "Read, edit and run code in a sandboxed workdir",
                "tags": ["coding", "tools", "sandbox"],
            }
        ],
    }


def agent_card(cfg: SparkConfig, url: str) -> Any:
    """v1.0 Agent Card proto served at ``/.well-known/agent-card.json``."""
    del cfg
    from a2a.types import AgentCapabilities, AgentCard, AgentInterface, AgentSkill

    return AgentCard(
        name="spark",
        description=(
            "Spark — browser-native, cross-platform AI coding application "
            "with auditable approval, sandboxing and rollback. "
            "Bring any OpenAI-compatible endpoint."
        ),
        version=_spark_version(),
        supported_interfaces=[
            AgentInterface(
                url=url,
                protocol_binding="JSONRPC",
                protocol_version=A2A_PROTOCOL_VERSION,
            )
        ],
        capabilities=AgentCapabilities(streaming=True, push_notifications=False),
        default_input_modes=["text/plain"],
        default_output_modes=["text/plain"],
        skills=[
            AgentSkill(
                id="coding",
                name="coding agent",
                description="Read, edit and run code in a sandboxed workdir",
                tags=["coding", "tools", "sandbox"],
            )
        ],
    )


class SparkJsonRpcDispatcher:
    """SDK dispatcher plus Spark's ``ping`` extension.

    ``ping`` is not an A2A standard method, but existing Spark health checks
    use it. Everything else is delegated to ``a2a-sdk`` so method routing,
    validation and v0.3 adaptation stay in one maintained place.
    """

    def __init__(self, handler: Any) -> None:
        _require_sdk()
        from a2a.server.routes.jsonrpc_dispatcher import JsonRpcDispatcher

        self._dispatcher = JsonRpcDispatcher(
            request_handler=handler,
            enable_v0_3_compat=True,
        )

    async def handle_requests(self, request: Any) -> Any:
        from starlette.responses import JSONResponse

        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            return await self._dispatcher.handle_requests(request)
        if not isinstance(body, dict) or body.get("method") != "ping":
            return await self._dispatcher.handle_requests(request)
        if body.get("jsonrpc") != "2.0":
            return await self._dispatcher.handle_requests(request)
        request_id = body.get("id")
        if isinstance(request_id, bool) or not isinstance(request_id, str | int | None):
            return await self._dispatcher.handle_requests(request)
        return JSONResponse({"jsonrpc": "2.0", "id": request_id, "result": {}})


class A2AServer:
    """Small lifecycle wrapper around uvicorn for ``serve_forever()`` callers."""

    def __init__(self, app: Any, sock: socket.socket, state: A2AState) -> None:
        import uvicorn

        self._sock = sock
        self._state = state
        self._served = threading.Event()
        self._server = uvicorn.Server(
            uvicorn.Config(
                app,
                log_level="warning",
                access_log=False,
                lifespan="on",
            )
        )
        self.a2a_state = state

    @property
    def server_address(self) -> tuple[Any, ...]:
        return self._sock.getsockname()

    def serve_forever(self) -> None:
        try:
            self._server.run(sockets=[self._sock])
        finally:
            self._served.set()

    def shutdown(self) -> None:
        self._server.should_exit = True
        self._served.wait(timeout=10)

    def server_close(self) -> None:
        try:
            self._sock.close()
        except OSError:
            pass
        self._state.close()


def _build_app(cfg: SparkConfig, base_url: str, state: A2AState) -> Any:
    _require_sdk()
    from a2a.server.request_handlers import DefaultRequestHandler
    from a2a.server.routes.agent_card_routes import create_agent_card_routes
    from a2a.server.tasks import InMemoryTaskStore
    from starlette.applications import Starlette
    from starlette.responses import JSONResponse
    from starlette.routing import Route

    card = agent_card(cfg, base_url)
    handler = DefaultRequestHandler(
        SparkAgentExecutor(state),
        InMemoryTaskStore(),
        card,
    )

    async def health(_request: Any) -> JSONResponse:
        return JSONResponse({"ok": True})

    async def legacy_card(_request: Any) -> JSONResponse:
        return JSONResponse(legacy_agent_card(cfg, base_url))

    @asynccontextmanager
    async def lifespan(_app: Any) -> AsyncIterator[None]:
        yield
        try:
            await handler.aclose()
        finally:
            state.close()

    routes = [
        *create_agent_card_routes(card),
        Route("/agent.json", endpoint=legacy_card, methods=["GET"]),
        Route("/health", endpoint=health, methods=["GET"]),
        Route("/", endpoint=SparkJsonRpcDispatcher(handler).handle_requests, methods=["POST"]),
    ]
    return Starlette(routes=routes, lifespan=lifespan)


def serve_a2a(
    workdir: Path,
    cfg: SparkConfig,
    host: str = "127.0.0.1",
    port: int = 0,
) -> tuple[A2AServer, str]:
    """Start an A2A server; return ``(server, base_url)``.

    The socket is bound here (before uvicorn starts) so ``port=0`` still yields
    a correct Agent Card URL. Caller owns ``shutdown()`` / ``server_close()``.
    """
    _require_sdk()
    state = A2AState(workdir, cfg)
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind((host, port))
    except OSError:
        sock.close()
        state.close()
        raise
    bound_host, bound_port = sock.getsockname()[:2]
    host_str = bound_host.decode() if isinstance(bound_host, bytes) else str(bound_host)
    base_url = f"http://{host_str}:{bound_port}"
    app = _build_app(cfg, base_url, state)
    return A2AServer(app, sock, state), base_url
