"""
Textile Logging - Centralized structured logging configuration using structlog.
"""

from __future__ import annotations

import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

import platformdirs
import structlog

__all__ = [
    "get_default_log_file",
    "setup_logging",
]


def get_default_log_file() -> Path:
    """Return the default path to the JSONL event audit log."""
    state_dir = Path(platformdirs.user_state_dir("textile"))
    state_dir.mkdir(parents=True, exist_ok=True)
    return state_dir / "events.jsonl"


def setup_logging(
    level: str | None = None,
    log_file: Path | None = None,
    *,
    enable_console: bool = True,
) -> None:
    """Configure structured logging for Textile daemon and CLI processes."""
    log_path = log_file or get_default_log_file()
    log_path.parent.mkdir(parents=True, exist_ok=True)
    effective_level = (level or os.getenv("TEXTILE_LOG_LEVEL", "DEBUG")).upper()

    shared_processors: list[Any] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    file_formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared_processors,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            structlog.processors.JSONRenderer(),
        ],
    )

    log_level = getattr(logging, effective_level, logging.DEBUG)
    root = logging.getLogger()
    root.setLevel(log_level)
    root.handlers.clear()

    # File handler: NDJSON formatted audit stream with rotation (10 MB, 5 backups)
    file_handler = RotatingFileHandler(
        str(log_path),
        maxBytes=10_000_000,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setFormatter(file_formatter)
    file_handler.setLevel(log_level)
    root.addHandler(file_handler)

    # Console handler: Colored output on interactive TTY, key-value otherwise
    if enable_console:
        console_formatter = structlog.stdlib.ProcessorFormatter(
            foreign_pre_chain=shared_processors,
            processors=[
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                structlog.dev.ConsoleRenderer(colors=sys.stderr.isatty()),
            ],
        )
        console_handler = logging.StreamHandler(sys.stderr)
        console_handler.setFormatter(console_formatter)
        console_handler.setLevel(log_level)
        root.addHandler(console_handler)
