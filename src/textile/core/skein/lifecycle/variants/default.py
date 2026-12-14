"""
Textile Skein Lifecycle - Default lifecycle hook dispatch and state synchronization.
"""

from __future__ import annotations

import contextlib
from typing import Any

from textile.core.skein.lifecycle.protocol import Lifecycle


class Default(Lifecycle):
    """Coordinates on_load and on_unload hooks across yarn activations."""

    def sync(
        self,
        current_active: dict[str, dict[str, Any]],
        new_active: dict[str, dict[str, Any]],
        all_yarns: dict[str, dict[str, Any]],
    ) -> None:
        to_unload = set(current_active.keys()) - set(new_active.keys())
        to_load = set(new_active.keys()) - set(current_active.keys())

        for name in to_unload:
            if name in all_yarns:
                yarn = all_yarns[name]
                handler = yarn.get("on_unload")
                if callable(handler):
                    with contextlib.suppress(
                        AttributeError,
                        ImportError,
                        KeyError,
                        LookupError,
                        NameError,
                        OSError,
                        TypeError,
                        ValueError,
                    ):
                        handler()

        for name in to_load:
            if name in all_yarns:
                yarn = all_yarns[name]
                handler = yarn.get("on_load")
                if callable(handler):
                    with contextlib.suppress(
                        AttributeError,
                        ImportError,
                        KeyError,
                        LookupError,
                        NameError,
                        OSError,
                        TypeError,
                        ValueError,
                    ):
                        handler()


__all__ = [
    "Default",
]
