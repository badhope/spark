"""Web process state; type primitives live in ``state_base`` and methods in ``state_parts``."""

from spark.asyncutil import run_coroutine_sync
from spark.config import save_config
from spark.providers.factory import create_provider
from spark.tools.mcp_bridge import McpBridge
from spark.web.state_base import (
    _ACTIVE_STATES_LOCK,
    MEMBER_SYSTEM_PROMPT,
    SessionRuntime,
    WebApprover,
    WebQuestionBridge,
    _generate_session_meta_async,
    _QueuedAutopilotSpec,
    logger,
)
from spark.web.state_parts.automations import AutomationsMixin
from spark.web.state_parts.core import CoreMixin
from spark.web.state_parts.queue import QueueMixin
from spark.web.state_parts.runtimes import RuntimesMixin
from spark.web.state_parts.status import StatusMixin


class SparkWebState(
    CoreMixin,
    RuntimesMixin,
    QueueMixin,
    AutomationsMixin,
    StatusMixin,
):
    """Web process state; method groups live in ``state_parts`` mixins."""


__all__ = [
    "McpBridge",
    "create_provider",
    "run_coroutine_sync",
    "save_config",
    'logger',
    'MEMBER_SYSTEM_PROMPT',
    '_ACTIVE_STATES_LOCK',
    'WebQuestionBridge',
    'WebApprover',
    '_QueuedAutopilotSpec',
    'SessionRuntime',
    '_generate_session_meta_async',
    'SparkWebState',
]
