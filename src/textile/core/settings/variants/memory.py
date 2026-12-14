"""
textile.core.settings.variants.memory - In-memory settings store.

Used for testing and ephemeral execution.
"""

from __future__ import annotations

from typing import Any

from textile.core.loom.settings import DEFAULT_LOOM_CONFIG, LoomConfig
from textile.core.settings.protocol import Settings
from textile.core.skein.settings import DEFAULT_SKEIN_CONFIG, SkeinConfig


class Memory(Settings):
    """In-memory settings store for unit tests and embedded execution."""

    def __init__(
        self,
        initial_disabled: set[str] | None = None,
        initial_settings: dict[str, dict[str, Any]] | None = None,
        initial_skein: dict[str, Any] | None = None,
        initial_loom: dict[str, Any] | None = None,
        *,
        initial: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        skein_data = {**DEFAULT_SKEIN_CONFIG, **(initial_skein or {})}
        if initial_disabled:
            skein_data["disabled_yarns"] = sorted(initial_disabled)
        self._skein_config = SkeinConfig.model_validate(skein_data)

        loom_data = {
            "security": {
                **DEFAULT_LOOM_CONFIG["security"],
                **(initial_loom or {}).get("security", {}),
            },
            "dispatch": {
                **DEFAULT_LOOM_CONFIG["dispatch"],
                **(initial_loom or {}).get("dispatch", {}),
            },
            "audit": {
                **DEFAULT_LOOM_CONFIG["audit"],
                **(initial_loom or {}).get("audit", {}),
            },
        }
        self._loom_config = LoomConfig.model_validate(loom_data)

        init_dict = initial_settings if initial_settings is not None else initial
        self._settings: dict[str, dict[str, Any]] = {
            k: v.copy() if isinstance(v, dict) else v
            for k, v in (init_dict or {}).items()
        }

    def load_skein_config(self) -> dict[str, Any]:
        return self._skein_config.model_dump()

    def save_skein_config(self, config: dict[str, Any]) -> None:
        self._skein_config = SkeinConfig.model_validate(config)

    def load_disabled_yarns(self) -> set[str]:
        return set(self._skein_config.disabled_yarns)

    def save_disabled_yarns(self, disabled_yarns: set[str]) -> None:
        self._skein_config.disabled_yarns = sorted(disabled_yarns)

    def load_loom_config(self) -> dict[str, Any]:
        return self._loom_config.model_dump()

    def save_loom_config(self, config: dict[str, Any]) -> None:
        self._loom_config = LoomConfig.model_validate(config)

    def load_settings(self) -> dict[str, dict[str, Any]]:
        return self._settings.copy()

    def save_settings(
        self,
        settings: dict[str, dict[str, Any]],
        schemas: dict[str, Any] | None = None,
    ) -> None:
        _ = schemas
        self._settings = settings.copy()


__all__ = [
    "Memory",
]
