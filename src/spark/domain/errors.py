"""Domain-level errors with stable, transport-neutral codes."""

from __future__ import annotations


class DomainError(Exception):
    """Base class for errors raised by domain services."""

    code = "domain_error"

    def __init__(self, message: str, *, details: dict | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class ValidationError(DomainError):
    code = "validation_error"


class NotFoundError(DomainError):
    code = "not_found"


class ConflictError(DomainError):
    code = "conflict"


__all__ = ["ConflictError", "DomainError", "NotFoundError", "ValidationError"]
