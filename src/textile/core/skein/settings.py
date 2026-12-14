"""
textile.core.skein.settings - Configuration schema and defaults for Skein mesh.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol, runtime_checkable

import platformdirs
from pydantic import BaseModel, ConfigDict, Field, field_validator


@runtime_checkable
class SkeinSettings(Protocol):
    """Protocol for persisting and loading Skein capability mesh and yarn settings."""

    def load_skein_config(self) -> dict[str, Any]:
        """Load full Skein configuration mapping."""
        ...

    def save_skein_config(self, config: dict[str, Any]) -> None:
        """Persist full Skein configuration mapping."""
        ...

    def load_disabled_yarns(self) -> set[str]:
        """Load set of disabled yarn names."""
        ...

    def save_disabled_yarns(self, disabled_yarns: set[str]) -> None:
        """Persist set of disabled yarn names."""
        ...

    def load_settings(self) -> dict[str, dict[str, Any]]:
        """Load dictionary of all yarn settings."""
        ...

    def save_settings(
        self,
        settings: dict[str, dict[str, Any]],
        schemas: dict[str, Any] | None = None,
    ) -> None:
        """Persist settings dictionary, optionally formatted against schemas."""
        ...


def default_yarn_search_paths() -> list[str]:
    """Return default canonical filesystem search path for Yarns."""
    return [str((Path(platformdirs.user_config_dir("textile")) / "yarns").resolve())]


class SkeinConfig(BaseModel):
    """Configuration schema for Skein capability mesh and yarn discovery."""

    model_config = ConfigDict(extra="ignore")

    disabled_yarns: list[str] = Field(default_factory=list)
    search_paths: list[str] = Field(default_factory=default_yarn_search_paths)
    layer_overrides: dict[str, Any] = Field(default_factory=dict)
    capability_routes: dict[str, Any] = Field(default_factory=dict)
    auto_reload_on_change: bool = True

    @field_validator("search_paths", mode="before")
    @classmethod
    def _normalize_empty_search_paths(cls, v: Any) -> Any:
        if isinstance(v, list) and not v:
            return default_yarn_search_paths()
        return v


DEFAULT_SKEIN_CONFIG: dict[str, Any] = SkeinConfig().model_dump()

__all__ = [
    "DEFAULT_SKEIN_CONFIG",
    "SkeinConfig",
    "SkeinSettings",
    "default_yarn_search_paths",
]
