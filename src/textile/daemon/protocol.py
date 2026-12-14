"""
Textile Daemon Protocols - IPC Server, Router, and Client Contracts.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

__all__ = [
    "Client",
    "Daemon",
    "Router",
]


@runtime_checkable
class Router(Protocol):
    """Contract for dispatching parsed RPC action requests."""

    async def dispatch(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Route an RPC request payload and return the response."""
        ...

    def reload(self) -> dict[str, Any]:
        """Reload yarns, recompile catalog, and refresh worker pools live."""
        ...


@runtime_checkable
class Daemon(Protocol):
    """Contract for background daemon server lifecycle and process management."""

    async def start(self) -> None:
        """Start listening on the Unix domain socket."""
        ...

    async def stop(self) -> None:
        """Stop listening and clean up socket and PID files."""
        ...

    async def serve_forever(self) -> None:
        """Serve client requests until shutdown signal is received."""
        ...

    @property
    def is_running(self) -> bool:
        """Return True if daemon is actively listening."""
        ...


@runtime_checkable
class Client(Protocol):
    """Contract for Unix domain socket RPC client."""

    async def request(self, action: str, params: dict[str, Any] | None = None) -> Any:
        """Send an action request to the daemon asynchronously."""
        ...
