"""Textile Loom Pipeline Context and Chain Composer.

Defines TaskContext data carrier and Russian-doll middleware pipeline builder.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

import structlog

from textile.core.loom.state import ALLOWED_TRANSITIONS, TaskState

logger = structlog.get_logger(__name__)


@dataclass(slots=True)
class TaskContext:
    """State carrier flowing through the Loom validation, authorization, and dispatch
    pipeline."""

    strand: dict[str, Any] = field(default_factory=dict)
    args: dict[str, Any] = field(default_factory=dict)
    otp: str | None = None
    strand_name: str = ""

    clean_args: dict[str, Any] = field(default_factory=dict)
    workspace_writable: bool = False
    state: TaskState = TaskState.RESOLVED
    error: str | None = None

    def __post_init__(self) -> None:
        if not self.strand_name and self.strand:
            self.strand_name = str(self.strand.get("name", ""))

    @classmethod
    def from_dict(
        cls,
        strand_dict: dict[str, Any],
        args: dict[str, Any] | None = None,
        otp: str | None = None,
    ) -> TaskContext:
        clean_args = args.copy() if args else {}
        raw_otp = otp if otp is not None else clean_args.pop("otp", None)
        clean_otp = (
            str(raw_otp).replace(" ", "").replace("-", "").strip()
            if raw_otp is not None
            else None
        )
        return cls(
            strand=strand_dict.copy(),
            args=clean_args,
            otp=clean_otp,
            strand_name=str(strand_dict.get("name", "")),
            state=TaskState.RESOLVED,
        )

    def transition(
        self, to_state: TaskState, subsystem: str = "", log_msg: str = ""
    ) -> bool:
        """Enforce valid transition graph."""
        if to_state not in ALLOWED_TRANSITIONS[self.state]:
            self.error = f"Illegal FSM transition: {self.state} -> {to_state}"
            logger.error(
                "textile.loom.fsm.illegal_transition",
                from_state=self.state.name,
                to_state=to_state.name,
                subsystem=subsystem,
                msg=log_msg,
            )
            return False

        logger.debug(
            "textile.loom.fsm.transition",
            from_state=self.state.name,
            to_state=to_state.name,
            subsystem=subsystem,
            msg=log_msg,
        )
        self.state = to_state
        return True


type Handler = Callable[[TaskContext], Awaitable[str]]
type Interceptor = Callable[[Handler], Handler]


def build_pipeline(
    interceptors: Sequence[Interceptor],
    handler: Handler,
) -> Handler:
    """Compose an interceptor pipeline around a terminal handler (Starlette / ASGI
    pattern)."""
    pipeline = handler
    for interceptor in reversed(interceptors):
        pipeline = interceptor(pipeline)
    return pipeline


__all__ = [
    "Handler",
    "Interceptor",
    "TaskContext",
    "build_pipeline",
]
