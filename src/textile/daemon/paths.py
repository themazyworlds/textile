"""Textile Daemon Filesystem and Socket Path Resolution.

Provides standard platform runtime directory paths for primary and event Unix domain
sockets.
"""

from __future__ import annotations

from pathlib import Path

import platformdirs


def get_runtime_dir() -> Path:
    """Resolve and ensure the user runtime directory for Textile Unix domain sockets."""
    runtime_dir = Path(platformdirs.user_runtime_dir("textile"))
    runtime_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    return runtime_dir


def get_primary_socket_path() -> Path:
    """Return filesystem path for the primary request/response Unix domain socket."""
    return get_runtime_dir() / "textile.sock"


def get_pid_file_path() -> Path:
    """Return filesystem path for the daemon process ID lock file."""
    return get_runtime_dir() / "textile.pid"


__all__ = [
    "get_pid_file_path",
    "get_primary_socket_path",
    "get_runtime_dir",
]
