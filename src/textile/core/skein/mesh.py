"""
Textile Skein - Layer 3 Intent Policy Engine, Yarn Enablement, and Settings Registry.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any

import structlog

from textile.core.skein.catalog import Catalog
from textile.core.skein.protocol import SkeinMesh

if TYPE_CHECKING:
    from textile.core.skein.settings import SkeinSettings

__all__ = ["Skein"]

logger = structlog.get_logger(__name__)


class Skein(SkeinMesh):
    """Manages yarn capability enablement status and settings persistence."""

    def __init__(
        self,
        settings_store: SkeinSettings,
        catalog: Catalog,
    ) -> None:
        self._lock = threading.RLock()
        self.settings_store: SkeinSettings = settings_store
        self.catalog = catalog
        self._disabled_yarns: set[str] = set()
        self._load_config()

    def set_catalog(self, catalog: Catalog) -> None:
        with self._lock:
            self.catalog = catalog

    def validate_yarn_exists(self, yarn_name: str) -> None:
        all_yarns = self.catalog.get_all_yarns()
        if yarn_name not in all_yarns:
            provider = self.catalog.get_yarn_for_strand(yarn_name)
            if provider:
                provider_name = provider.get("name", "")
                raise ValueError(
                    f"'{yarn_name}' is a strand on yarn '{provider_name}', "
                    f"not a yarn name. Did you mean yarn '{provider_name}'?"
                )
            raise ValueError(f"Yarn '{yarn_name}' not found.")

    def is_enabled(self, yarn_name: str) -> bool:
        return yarn_name not in self._disabled_yarns

    def enable_yarn(self, yarn_name: str) -> None:
        with self._lock:
            self.validate_yarn_exists(yarn_name)
            self._disabled_yarns.discard(yarn_name)
            self._save_config()
            logger.info("textile.skein.yarn.enabled", yarn=yarn_name)

    def disable_yarn(self, yarn_name: str) -> None:
        with self._lock:
            self.validate_yarn_exists(yarn_name)
            self._disabled_yarns.add(yarn_name)
            self._save_config()
            logger.info("textile.skein.yarn.disabled", yarn=yarn_name)

    def get_config(self) -> dict[str, Any]:
        return self.settings_store.load_skein_config()
        return {}

    def get_search_paths(self) -> list[Path]:
        """Return configured search paths for yarns from settings."""
        cfg = self.get_config()
        paths: list[Path] = []
        for p in cfg.get("search_paths", []):
            path_obj = Path(p).expanduser().resolve()
            if path_obj not in paths:
                paths.append(path_obj)
        return paths

    def get_layer_overrides(self) -> dict[str, int]:
        return {
            str(k): int(v)
            for k, v in self.get_config().get("layer_overrides", {}).items()
        }

    def get_capability_routes(self) -> dict[str, str]:
        return {
            str(k): str(v)
            for k, v in self.get_config().get("capability_routes", {}).items()
        }

    def _load_config(self) -> None:
        self._disabled_yarns = self.settings_store.load_disabled_yarns()

    def _save_config(self) -> None:
        self.settings_store.save_disabled_yarns(self._disabled_yarns)
