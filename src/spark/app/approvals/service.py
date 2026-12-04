"""Approval application service."""

from __future__ import annotations

from dataclasses import dataclass

from spark.domain.errors import ConflictError, NotFoundError
from spark.domain.ids import new_id
from spark.domain.models import ToolCallRef


@dataclass
class ApprovalRequest:
    id: str
    call: ToolCallRef
    summary: str = ""
    state: str = "pending"
    action: str = ""


class ApprovalService:
    """Track pending approval requests without knowing the transport."""

    def __init__(self) -> None:
        self._requests: dict[str, ApprovalRequest] = {}

    def request(self, call: ToolCallRef, *, summary: str = "") -> ApprovalRequest:
        req = ApprovalRequest(id=new_id("a_"), call=call, summary=summary)
        self._requests[req.id] = req
        return req

    def pending(self) -> list[ApprovalRequest]:
        return [r for r in self._requests.values() if r.state == "pending"]

    def decide(self, request_id: str, action: str) -> ApprovalRequest:
        if action not in {"allow", "deny"}:
            raise ConflictError(f"invalid approval action: {action}")
        req = self._requests.get(request_id)
        if req is None:
            raise NotFoundError(f"approval not found: {request_id}")
        if req.state != "pending":
            raise ConflictError(f"approval already decided: {request_id}")
        req.state = "decided"
        req.action = action
        return req


__all__ = ["ApprovalRequest", "ApprovalService"]
