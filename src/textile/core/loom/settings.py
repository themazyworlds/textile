"""
textile.core.loom.settings - Configuration schema and defaults for Loom execution.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field


@runtime_checkable
class LoomSettings(Protocol):
    """Protocol for persisting and loading Loom execution subsystem settings."""

    def load_loom_config(self) -> dict[str, Any]:
        """Load full Loom configuration mapping."""
        ...

    def save_loom_config(self, config: dict[str, Any]) -> None:
        """Persist full Loom configuration mapping."""
        ...


class LoomSecurityConfig(BaseModel):
    """Configuration schema for Loom security policy and TOTP authorization."""

    model_config = ConfigDict(extra="ignore")

    require_totp_for_all_mutations: bool = False
    totp_drift_window: int = 1


class LoomDispatchConfig(BaseModel):
    """Configuration schema for Loom dispatch workers and zygote pool."""

    model_config = ConfigDict(extra="ignore")

    zygote_idle_timeout_seconds: float = 300.0
    max_concurrent_workers: int = 16


class LoomAuditConfig(BaseModel):
    """Configuration schema for Loom execution audit logging."""

    model_config = ConfigDict(extra="ignore")

    enabled: bool = False
    log_path: str = ""


class LoomConfig(BaseModel):
    """Configuration schema for Loom execution subsystem."""

    model_config = ConfigDict(extra="ignore")

    security: LoomSecurityConfig = Field(default_factory=LoomSecurityConfig)
    dispatch: LoomDispatchConfig = Field(default_factory=LoomDispatchConfig)
    audit: LoomAuditConfig = Field(default_factory=LoomAuditConfig)


DEFAULT_LOOM_CONFIG: dict[str, Any] = LoomConfig().model_dump()

__all__ = [
    "DEFAULT_LOOM_CONFIG",
    "LoomAuditConfig",
    "LoomConfig",
    "LoomDispatchConfig",
    "LoomSecurityConfig",
    "LoomSettings",
]
