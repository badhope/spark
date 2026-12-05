from __future__ import annotations

from typing import AsyncIterator, Protocol

from spark.capabilities import ModelCapabilities
from spark.models import ChatDelta, ChatMessage


class Provider(Protocol):
    capabilities: ModelCapabilities

    def stream(
        self,
        messages: list[ChatMessage],
        tools: list[dict],
        effort: str | None = None,
    ) -> AsyncIterator[ChatDelta]: ...
