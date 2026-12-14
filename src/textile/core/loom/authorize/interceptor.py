"""Loom Stage 3 Middleware: Authorization and 2FA Policy Gate Interceptor."""

from __future__ import annotations

import time

import structlog

from textile.core.loom.authorize.protocol import Authorizer
from textile.core.loom.context import Handler, Interceptor, TaskContext
from textile.core.loom.state import TaskState

__all__ = ["create_authorization_interceptor"]

logger = structlog.get_logger(__name__)


def create_authorization_interceptor(authorizer: Authorizer) -> Interceptor:
    """Create authorization and 2FA policy gate interceptor."""

    def _interceptor(next_fn: Handler) -> Handler:
        async def _authorize(ctx: TaskContext) -> str:
            if ctx.strand is None:
                ctx.transition(
                    TaskState.FAILED, "SENTRY", "No strand resolved for authorization"
                )
                logger.error(
                    "textile.loom.authorize.failed",
                    error="Missing strand execution context",
                )
                return "Error: Missing strand execution context"

            effective_otp = ctx.otp or (
                ctx.clean_args.pop("otp", None)
                if isinstance(ctx.clean_args, dict)
                else None
            )
            if effective_otp is not None:
                effective_otp = (
                    str(effective_otp).replace(" ", "").replace("-", "").strip() or None
                )
            start_time = time.perf_counter()
            passed, error_msg = authorizer.authorize(ctx.strand, otp=effective_otp)
            elapsed_ms = (time.perf_counter() - start_time) * 1000.0

            if not passed:
                if error_msg and "2FA" in error_msg and not effective_otp:
                    ctx.transition(
                        TaskState.CHALLENGED,
                        "SENTRY",
                        f"Strand '{ctx.strand_name}' requires 2FA confirmation",
                    )
                    logger.info(
                        "textile.loom.authorize.challenge_2fa",
                        error=error_msg,
                        duration_ms=round(elapsed_ms, 3),
                    )
                    return (
                        f"Confirmation is required for '{ctx.strand_name}'. "
                        "A 6-digit confirmation code has been displayed on the user's "
                        "desktop screen. Kindly ask the user for the confirmation "
                        f"code, then call '{ctx.strand_name}' again passing "
                        "otp='<code_from_user>'."
                    )
                ctx.transition(
                    TaskState.FAILED, "SENTRY", error_msg or "Authorization Failed"
                )
                logger.warning(
                    "textile.loom.authorize.denied",
                    error=error_msg or "Authorization Failed",
                    duration_ms=round(elapsed_ms, 3),
                )
                if error_msg and not error_msg.startswith("Error:"):
                    return f"Error: {error_msg}"
                return error_msg or "Error: Authorization Failed"

            ctx.workspace_writable = authorizer.is_workspace_writable(ctx.strand)
            ctx.transition(
                TaskState.AUTHORIZED,
                "SENTRY",
                f"Authorized (writable={ctx.workspace_writable})",
            )
            logger.info(
                "textile.loom.authorize.granted",
                writable=ctx.workspace_writable,
                has_otp=bool(effective_otp),
                duration_ms=round(elapsed_ms, 3),
            )
            return await next_fn(ctx)

        return _authorize

    return _interceptor
