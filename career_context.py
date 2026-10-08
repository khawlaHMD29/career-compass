"""Trusted per-run context constructed by CareerCompass entry points."""

from dataclasses import dataclass
from typing import Literal


ContextSource = Literal["browser", "cli", "studio", "mcp"]


@dataclass(frozen=True)
class CareerContext:
    """Identity and provenance supplied by application code, never by the model."""

    thread_id: str
    source: ContextSource

    def __post_init__(self) -> None:
        if not isinstance(self.thread_id, str) or not self.thread_id.strip():
            raise ValueError("trusted context requires a thread id")
        if self.source not in {"browser", "cli", "studio", "mcp"}:
            raise ValueError("trusted context has an unknown source")


class TrustedContextRequired(RuntimeError):
    """A stateful operation was called without server-created context."""


def require_context(value: object) -> CareerContext:
    """Return a validated CareerContext or fail closed."""
    if not isinstance(value, CareerContext):
        raise TrustedContextRequired("trusted runtime context is required")
    return value
