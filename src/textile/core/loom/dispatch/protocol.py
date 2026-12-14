"""Loom Stage 4: Dispatch Protocol."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

if TYPE_CHECKING:
    from textile.core.loom.context import TaskContext

__all__ = ["Dispatcher", "Runner"]


@runtime_checkable
class Runner(Protocol):
    """Contract for custom execution runners executing strands."""

    async def execute(
        self,
        strand: Any,
        yarn: Any,
        args: dict[str, Any],
        *,
        timeout: float | None = None,
        workspace_writable: bool | None = None,
    ) -> Any:
        """Execute strand handler with given args and options."""
        ...


@runtime_checkable
class Dispatcher(Protocol):
    """Contract for dispatching and executing a task context."""

    async def dispatch(self, ctx: TaskContext) -> str:
        """Execute the task and return result string."""
        ...
