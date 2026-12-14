"""
textile.core.skein.registry - Out-of-process Yarn discovery and manifest loading.
"""

from __future__ import annotations

import contextlib
import subprocess
from pathlib import Path
from typing import Any

import orjson
import platformdirs

DEFAULT_LAYER: int = 50


def get_catalog_cache_path() -> Path:
    """Return path to persistent catalog cache file."""
    cache_dir = Path(platformdirs.user_cache_dir("textile"))
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir / "catalog.json"


def load_cached_catalog() -> dict[str, Any]:
    """Read cached catalog dictionary from disk."""
    cache_file = get_catalog_cache_path()
    if cache_file.is_file():
        with contextlib.suppress(Exception):
            return orjson.loads(cache_file.read_bytes())
    return {}


def save_cached_catalog(data: dict[str, Any]) -> None:
    """Write catalog dictionary to persistent cache file."""
    cache_file = get_catalog_cache_path()
    with contextlib.suppress(Exception):
        cache_file.write_bytes(orjson.dumps(data, option=orjson.OPT_INDENT_2))


def probe_yarn_manifest(yarn_dir: Path) -> dict[str, Any] | None:
    """Execute yarn's own python environment with -m needle manifest."""
    python_bin = yarn_dir / ".venv" / "bin" / "python"
    if not python_bin.is_file():
        return None

    try:
        res = subprocess.run(
            [str(python_bin), "-m", "needle", "manifest"],
            cwd=str(yarn_dir),
            capture_output=True,
            timeout=10.0,
            check=False,
        )
        if res.returncode == 0 and res.stdout:
            data = orjson.loads(res.stdout)
            if isinstance(data, dict):
                return data
    except (
        AttributeError,
        ImportError,
        KeyError,
        LookupError,
        NameError,
        OSError,
        TypeError,
        ValueError,
        subprocess.SubprocessError,
    ):
        pass

    return None


def _load_manifest_for_entry(
    entry_resolved: Path,
    cache: dict[str, Any],
) -> tuple[dict[str, Any] | None, bool]:
    """Resolve manifest from cache or probe subprocess."""
    entry_str = str(entry_resolved)
    cache_record = cache.get(entry_str)

    try:
        current_mtime = entry_resolved.stat().st_mtime
    except OSError:
        current_mtime = 0.0

    if (
        cache_record
        and isinstance(cache_record, dict)
        and cache_record.get("mtime") == current_mtime
    ):
        manifest_cached = cache_record.get("manifest")
        if manifest_cached:
            return manifest_cached, False

    manifest = probe_yarn_manifest(entry_resolved)
    if manifest:
        cache[entry_str] = {
            "mtime": current_mtime,
            "manifest": manifest,
        }
        return manifest, True

    return None, False


def discover_yarns(search_paths: list[Path]) -> dict[str, dict[str, Any]]:
    """Scan search paths for yarn directories and resolve their manifests into
    dictionaries."""
    discovered: dict[str, dict[str, Any]] = {}
    cache = load_cached_catalog()
    cache_updated = False

    for base_path in search_paths:
        if not base_path.is_dir():
            continue

        for entry in base_path.iterdir():
            if entry.name.startswith((".", "_")):
                continue

            entry_resolved = entry.resolve()
            if not entry_resolved.is_dir():
                continue

            manifest, updated = _load_manifest_for_entry(entry_resolved, cache)
            if updated:
                cache_updated = True

            if manifest:
                canonical_entry = entry_resolved / f"{entry_resolved.name}.py"
                loc = canonical_entry if canonical_entry.is_file() else entry_resolved
                yarn_name = str(manifest.get("yarn") or entry_resolved.stem)
                manifest_dict = dict(manifest)
                manifest_dict["name"] = yarn_name
                manifest_dict["location"] = str(loc)
                manifest_dict["layer"] = int(manifest.get("layer", DEFAULT_LAYER))
                discovered[yarn_name] = manifest_dict

    if cache_updated:
        save_cached_catalog(cache)

    return discovered


__all__ = [
    "discover_yarns",
    "get_catalog_cache_path",
    "load_cached_catalog",
    "probe_yarn_manifest",
    "save_cached_catalog",
]
