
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
