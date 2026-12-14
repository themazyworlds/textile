"""Loom Stage 2: Validation Interceptor."""

from __future__ import annotations

import time

import structlog

from textile.core.loom.context import Handler, Interceptor, TaskContext
from textile.core.loom.state import TaskState
from textile.core.loom.validate.protocol import Validator

__all__ = ["create_validation_interceptor"]

logger = structlog.get_logger(__name__)


def create_validation_interceptor(validator: Validator) -> Interceptor:
    """Factory returning standard argument validation interceptor."""

    def _interceptor(next_fn: Handler) -> Handler:
        async def _validate(ctx: TaskContext) -> str:
            ctx.transition(
                TaskState.VALIDATING, "LOOM", "Validating arguments against schema"
            )

            if ctx.strand is None:
                ctx.transition(
                    TaskState.FAILED, "LOOM", "No strand resolved for validation"
                )
                logger.error(
                    "textile.loom.validate.failed",
                    error="No strand resolved for validation",
                )
                return "Error: Internal resolution failure"

            clean_args = ctx.args.copy()
            clean_args.pop("otp", None)

            start_time = time.perf_counter()
            val_err, coerced = validator.validate(ctx.strand, clean_args)
            elapsed_ms = (time.perf_counter() - start_time) * 1000.0

            if val_err:
                ctx.transition(TaskState.FAILED, "LOOM", f"Error: {val_err}")
                logger.warning(
                    "textile.loom.validate.failed",
                    error=str(val_err),
                    duration_ms=round(elapsed_ms, 3),
                )
                return f"Error: {val_err}"

            ctx.clean_args = coerced
            ctx.transition(
                TaskState.VALIDATED, "LOOM", "Arguments coerced and validated"
            )
            logger.debug(
                "textile.loom.validate.passed",
                param_count=len(coerced),
                duration_ms=round(elapsed_ms, 3),
            )

            return await next_fn(ctx)

        return _validate

    return _interceptor
