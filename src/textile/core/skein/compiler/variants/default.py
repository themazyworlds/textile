"""
Textile Skein Compiler - Compiles active yarns into an immutable Memory.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING, Any

from textile.core.skein.catalog.variants.memory import Memory
from textile.core.skein.compiler.protocol import Compiler

if TYPE_CHECKING:
    from textile.core.skein.settings import SkeinSettings

DEFAULT_LAYER: int = 50


class StrandCollisionError(Exception):
    """Raised when two strands with identical names collide in the catalog."""

    def __init__(self, strand_name: str, yarn_a: str, yarn_b: str) -> None:
        super().__init__(
            f"Collision detected: strand '{strand_name}' is declared in both "
            f"'{yarn_a}' and '{yarn_b}'"
        )
        self.strand_name = strand_name
        self.yarn_a = yarn_a
        self.yarn_b = yarn_b


def _filter_and_sort_yarns(
    active_yarns: Iterable[dict[str, Any]],
    disabled_set: set[str],
    layer_overrides: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    overrides = layer_overrides or {}
    filtered = [
        y
        for y in active_yarns
        if str(y.get("name") or y.get("yarn", "")) not in disabled_set
    ]

    def _layer_key(y: dict[str, Any]) -> int:
        name = str(y.get("name") or y.get("yarn", ""))
        if name in overrides:
            return overrides[name]
        return int(y.get("layer", DEFAULT_LAYER))

    return sorted(filtered, key=_layer_key)


def _find_route_winner(
    providers: list[dict[str, Any]],
    target: str,
) -> dict[str, Any] | None:
    for p in providers:
        name_val = str(p.get("name", ""))
        yarn_name_val = str(p.get("yarn_name", ""))
        if target in (name_val, yarn_name_val, f"{yarn_name_val}.{name_val}"):
            return p
    return None


def _compute_overrides(
    cap_providers: dict[str, list[dict[str, Any]]],
    raw_strands: dict[str, dict[str, Any]],
    capability_routes: dict[str, str] | None = None,
) -> dict[str, tuple[str, str]]:
    overrides: dict[str, tuple[str, str]] = {}
    routes = capability_routes or {}

    for cap, providers in cap_providers.items():
        if not providers:
            continue
        winner: dict[str, Any] | None = None
        if cap in routes:
            winner = _find_route_winner(providers, routes[cap])
        if winner is None and len(providers) > 1:
            winner = providers[-1]

        if winner is not None and len(providers) > 1:
            for lower in providers:
                if lower["name"] != winner["name"]:
                    overrides[str(lower["name"])] = (
                        str(winner.get("yarn_name")),
                        str(winner.get("name")),
                    )
                    override_entry = dict(winner)
                    override_entry["name"] = lower["name"]
                    override_entry["canonical_name"] = winner.get("name")
                    raw_strands[str(lower["name"])] = override_entry
    return overrides


def _process_yarn_strands(
    yarn_dict: dict[str, Any],
    layer_overrides: dict[str, int],
    raw_strands: dict[str, dict[str, Any]],
    cap_map: dict[str, dict[str, Any]],
    cap_providers: dict[str, list[dict[str, Any]]],
) -> None:
    y_name = str(yarn_dict.get("name") or yarn_dict.get("yarn", ""))
    y_loc = str(yarn_dict.get("location", ""))
    effective_layer = layer_overrides.get(
        y_name, int(yarn_dict.get("layer", DEFAULT_LAYER))
    )

    for s in yarn_dict.get("strands", []):
        s_name = s["name"]
        s_cap = s.get("capability")

        strand_entry = dict(s)
        strand_entry["yarn_name"] = y_name
        strand_entry["location"] = y_loc
        strand_entry["layer"] = effective_layer

        if s_name in raw_strands and not s_cap:
            existing = raw_strands[s_name]
            if existing.get("yarn_name") != y_name:
                raise StrandCollisionError(
                    s_name, str(existing.get("yarn_name")), y_name
                )

        raw_strands[s_name] = strand_entry
        if s_cap:
            cap_map[s_cap] = strand_entry
            cap_providers.setdefault(s_cap, []).append(strand_entry)


def _process_yarn_cords(
    yarn_dict: dict[str, Any],
    layer_overrides: dict[str, int],
    raw_cords: dict[str, dict[str, Any]],
) -> None:
    y_name = str(yarn_dict.get("name") or yarn_dict.get("yarn", ""))
    y_loc = str(yarn_dict.get("location", ""))
    effective_layer = layer_overrides.get(
        y_name, int(yarn_dict.get("layer", DEFAULT_LAYER))
    )

    for c in yarn_dict.get("cords", []):
        c_name = str(c["name"])
        canonical = f"{y_name}.{c_name}" if y_name else c_name
        cord_entry = dict(c)
        cord_entry["canonical_name"] = canonical
        cord_entry["yarn_name"] = y_name
        cord_entry["location"] = y_loc
        cord_entry["layer"] = effective_layer
        raw_cords[canonical] = cord_entry


def _apply_capability_routes(
    cap_providers: dict[str, list[dict[str, Any]]],
    cap_map: dict[str, dict[str, Any]],
    capability_routes: dict[str, str],
) -> None:
    for cap, route_target in capability_routes.items():
        if cap in cap_providers:
            route_winner = _find_route_winner(cap_providers[cap], route_target)
            if route_winner is not None:
                cap_map[cap] = route_winner


class Default(Compiler):
    """Compiles active Yarns into a canonical symbol catalog."""

    def __init__(self, settings_store: SkeinSettings | None = None) -> None:
        self.settings_store = settings_store

    def compile(
        self,
        active_yarns: Iterable[dict[str, Any]],
        all_yarns: dict[str, dict[str, Any]] | None = None,
    ) -> Memory:
        yarn_map: dict[str, dict[str, Any]] = dict(all_yarns or {})
        skein_config = (
            self.settings_store.load_skein_config()
            if self.settings_store is not None
            else {}
        )
        disabled_set: set[str] = set(skein_config.get("disabled_yarns", []))
        layer_overrides: dict[str, int] = {
            str(k): int(v) for k, v in skein_config.get("layer_overrides", {}).items()
        }
        capability_routes: dict[str, str] = {
            str(k): str(v) for k, v in skein_config.get("capability_routes", {}).items()
        }

        for y in active_yarns:
            y_name = str(y.get("name") or y.get("yarn", ""))
            if y_name and y_name not in yarn_map:
                yarn_map[y_name] = y

        sorted_yarns = _filter_and_sort_yarns(
            active_yarns, disabled_set, layer_overrides
        )
        raw_strands: dict[str, dict[str, Any]] = {}
        raw_cords: dict[str, dict[str, Any]] = {}
        cap_map: dict[str, dict[str, Any]] = {}
        active_yarn_map: dict[str, dict[str, Any]] = {}
        cap_providers: dict[str, list[dict[str, Any]]] = {}

        for yarn_dict in sorted_yarns:
            y_name = str(yarn_dict.get("name") or yarn_dict.get("yarn", ""))
            if y_name:
                active_yarn_map[y_name] = yarn_dict
            _process_yarn_strands(
                yarn_dict, layer_overrides, raw_strands, cap_map, cap_providers
            )
            _process_yarn_cords(yarn_dict, layer_overrides, raw_cords)

        overrides = _compute_overrides(cap_providers, raw_strands, capability_routes)
        _apply_capability_routes(cap_providers, cap_map, capability_routes)

        return Memory(
            _strands=raw_strands,
            _cords=raw_cords,
            _yarns=yarn_map,
            _active_yarns=active_yarn_map,
            _capabilities=cap_map,
            _overrides=overrides,
        )


__all__ = [
    "DEFAULT_LAYER",
    "Default",
    "StrandCollisionError",
]
