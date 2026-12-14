"""Textile Loom Task State Machine.

Defines valid lifecycle states and enforces legal transition edges.
"""

from enum import StrEnum


class TaskState(StrEnum):
    PENDING = "PENDING"
    RESOLVED = "RESOLVED"
    VALIDATING = "VALIDATING"
    VALIDATED = "VALIDATED"
    CHALLENGED = "CHALLENGED"
    AUTHORIZED = "AUTHORIZED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


ALLOWED_TRANSITIONS: dict[TaskState, set[TaskState]] = {
    TaskState.PENDING: {TaskState.RESOLVED, TaskState.FAILED},
    TaskState.RESOLVED: {TaskState.VALIDATING, TaskState.FAILED},
    TaskState.VALIDATING: {TaskState.VALIDATED, TaskState.FAILED},
    TaskState.VALIDATED: {TaskState.CHALLENGED, TaskState.AUTHORIZED, TaskState.FAILED},
    TaskState.CHALLENGED: {TaskState.AUTHORIZED, TaskState.FAILED, TaskState.CANCELLED},
    TaskState.AUTHORIZED: {TaskState.RUNNING, TaskState.FAILED, TaskState.CANCELLED},
    TaskState.RUNNING: {TaskState.COMPLETED, TaskState.FAILED, TaskState.CANCELLED},
    TaskState.COMPLETED: set(),
    TaskState.FAILED: set(),
    TaskState.CANCELLED: set(),
}

__all__ = ["ALLOWED_TRANSITIONS", "TaskState"]
