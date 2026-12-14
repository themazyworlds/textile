"""Textile Loom Execution Pipeline and Runtime Engine."""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any

import structlog

from textile.core.loom.authorize import (
    TOTP,
    Authorizer,
)
from textile.core.loom.authorize.interceptor import (
    create_authorization_interceptor,
)
from textile.core.loom.context import (
    TaskContext,
    build_pipeline,
)
from textile.core.loom.dispatch import (
    Dispatcher,
    Standard,
)
from textile.core.loom.protocol import LoomEngine
from textile.core.loom.validate import (
    Schema,
    Validator,
)
from textile.core.loom.validate.interceptor import (
    create_validation_interceptor,
)

if TYPE_CHECKING:
    from textile.core.loom.settings import LoomSettings

type PipelineHandler = Callable[[TaskContext], Awaitable[str]]

__all__ = [
    "Loom",
    "PipelineHandler",
    "TaskContext",
    "build_pipeline",
    "create_pipeline",
]

logger = structlog.get_logger(__name__)


def create_pipeline(
    validator: Validator | None = None,
    authorizer: Authorizer | None = None,
    dispatcher: Dispatcher | None = None,
    settings: LoomSettings | None = None,
) -> PipelineHandler:
    """Wire validation, authorization, and dispatch stages into a callable execution
    pipeline."""
    val = validator or Schema()
    auth = authorizer or TOTP(settings=settings)
    disp = dispatcher or Standard(settings=settings)
    return build_pipeline(
        [
            create_validation_interceptor(val),
            create_authorization_interceptor(auth),
        ],
        handler=disp.dispatch,
    )


class Loom(LoomEngine):
    """Central runtime dispatch engine managing strand execution pipeline."""

    def __init__(
        self,
        pipeline: PipelineHandler | None = None,
        dispatcher: Dispatcher | None = None,
        settings: LoomSettings | None = None,
    ) -> None:
        self.settings = settings
        self.dispatcher = dispatcher or Standard(settings=settings)
        self.pipeline = pipeline or create_pipeline(
            dispatcher=self.dispatcher, settings=settings
        )

    async def execute(
        self,
        strand_info: dict[str, Any],
        args: dict[str, Any] | None = None,
        otp: str | None = None,
    ) -> str:
        if not isinstance(strand_info, dict):
            raise TypeError(
                "Loom.execute() expects a dictionary, "
                f"got {type(strand_info).__name__}."
            )

        strand_name = str(strand_info.get("name", ""))
        yarn_name = str(strand_info.get("yarn_name", ""))
        structlog.contextvars.bind_contextvars(
            strand=strand_name,
            yarn=yarn_name,
        )
        logger.debug(
            "textile.loom.pipeline.started",
            strand=strand_name,
            yarn=yarn_name,
            has_otp=bool(otp),
        )
        start_time = time.perf_counter()
        ctx = TaskContext.from_dict(strand_info, args=args, otp=otp)
        try:
            res = await self.pipeline(ctx)
            elapsed_ms = (time.perf_counter() - start_time) * 1000.0
            logger.info(
                "textile.loom.pipeline.completed",
                strand=strand_name,
                yarn=yarn_name,
                duration_ms=round(elapsed_ms, 3),
            )
            return res
        except Exception as err:
            elapsed_ms = (time.perf_counter() - start_time) * 1000.0
            logger.error(
                "textile.loom.pipeline.failed",
                strand=strand_name,
                yarn=yarn_name,
                duration_ms=round(elapsed_ms, 3),
                error=str(err),
                exc_info=True,
            )
            raise
