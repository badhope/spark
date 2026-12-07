"""Port: MCP gateway used by tool handlers for resources and prompts."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class McpGateway(Protocol):
    errors: list[str]

    async def call(self, namespaced: str, arguments: dict[str, Any]) -> Any: ...

    async def list_resources(self) -> list[dict[str, Any]]: ...

    async def read_resource(self, server: str, uri: str) -> Any: ...

    async def list_prompts(self) -> list[dict[str, Any]]: ...

    async def get_prompt(
        self, server: str, name: str, arguments: dict[str, Any]
    ) -> Any: ...


__all__ = ["McpGateway"]
