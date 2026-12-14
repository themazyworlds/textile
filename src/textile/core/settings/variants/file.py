"""
textile.core.settings.variants.file - File-backed settings store.

Uses textile.toml and yarns.toml.
"""

from __future__ import annotations

import contextlib
import tomllib
from pathlib import Path
from typing import Any, get_args, get_origin

import platformdirs
import tomli_w

from textile.core.loom.settings import LoomConfig
from textile.core.settings.model import TextileSettings
from textile.core.settings.protocol import Settings
from textile.core.skein.settings import SkeinConfig


def _format_type_name(annotation: Any) -> str:
    if annotation is None or annotation is type(None):
        return "none"
    origin = get_origin(annotation)
    args = get_args(annotation)
    if origin is None:
        return annotation.__name__ if isinstance(annotation, type) else str(annotation)
    origin_name = getattr(origin, "__name__", str(origin)).lower()
    if "union" in origin_name:
        non_none = [a for a in args if a is not type(None)]
        return (
            f"optional[{_format_type_name(non_none[0])}]"
            if len(non_none) == 1
            else " | ".join(_format_type_name(a) for a in args)
        )
    if "literal" in origin_name:
        choices = ", ".join(f'"{a}"' if isinstance(a, str) else str(a) for a in args)
        return f"choice: [{choices}]"
    if args:
        arg_names = ", ".join(_format_type_name(a) for a in args)
        return f"{origin_name}[{arg_names}]"
    return origin_name


def _format_toml_literal(val: Any) -> str:
    if val is None:
        return '""'
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, (int, float)):
        return str(val)
    if isinstance(val, list):
        items = [_format_toml_literal(v) for v in val]
        return f"[{', '.join(items)}]"
    s = str(val).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{s}"'


def _format_model_field_lines(
    fields: dict[str, Any],
    yarn_current: dict[str, Any],
) -> list[str]:
    lines: list[str] = []
    for f_name, f_info in sorted(fields.items()):
        type_str = _format_type_name(getattr(f_info, "annotation", None))
        val = yarn_current.get(f_name)
        if val is None:
            default_fac = getattr(f_info, "default_factory", None)
            val = (
                default_fac()
                if default_fac is not None
                else getattr(f_info, "default", "")
            )
            if type(val).__name__ == "PydanticUndefinedType":
                val = ""
        desc = getattr(f_info, "description", None)
        if desc:
            lines.extend(f"# {desc_line}" for desc_line in str(desc).splitlines())
        lines.extend((
            f"# type: {type_str}",
            f"{f_name} = {_format_toml_literal(val)}",
            "",
        ))
    return lines


def _format_dict_field_lines(
    items: dict[str, Any],
    yarn_current: dict[str, Any],
) -> list[str]:
    lines: list[str] = []
    for f_name, item_or_val in sorted(items.items()):
        if isinstance(item_or_val, dict):
            desc = item_or_val.get("description", "")
            choices = item_or_val.get("choices")
            default_val = item_or_val.get("default")
            val = yarn_current.get(f_name, default_val)
            fallback_type = (
                type(default_val).__name__ if default_val is not None else "str"
            )
            type_str = item_or_val.get("type", fallback_type)
            if desc:
                lines.extend(f"# {desc_line}" for desc_line in str(desc).splitlines())
            if choices and isinstance(choices, (list, tuple)):
                choices_str = ", ".join(
                    f'"{c}"' if isinstance(c, str) else str(c) for c in choices
                )
                lines.append(f"# choices: [{choices_str}]")
            lines.extend((
                f"# type: {type_str}",
                f"{f_name} = {_format_toml_literal(val)}",
                "",
            ))
        else:
            val = yarn_current.get(f_name, item_or_val)
            type_str = type(item_or_val).__name__ if item_or_val is not None else "str"
            lines.extend((
                f"# type: {type_str}",
                f"{f_name} = {_format_toml_literal(val)}",
                "",
            ))
    return lines


def generate_documented_toml(
    yarn_schemas: dict[str, Any],
    current_settings: dict[str, dict[str, Any]] | None = None,
) -> str:
    """Generate a self-documented yarns.toml template from schemas and defaults."""
    sections: list[str] = [
        "# Textile Yarn Settings",
        "# Edit any setting below to customize per-yarn configuration.",
        "",
    ]
    current = current_settings or {}

    for yarn_name, schema_or_dict in sorted(yarn_schemas.items()):
        sections.append(f"[{yarn_name}]")
        yarn_current = current.get(yarn_name, {})

        if hasattr(schema_or_dict, "model_fields"):
            fields = getattr(schema_or_dict, "model_fields", None)
            if fields:
                sections.extend(_format_model_field_lines(fields, yarn_current))
        elif isinstance(schema_or_dict, dict):
            sections.extend(_format_dict_field_lines(schema_or_dict, yarn_current))

    return "\n".join(sections).strip() + "\n"


def dumps_toml(data: dict[str, Any]) -> str:
    """Format an arbitrary settings dictionary into valid TOML format."""
    return tomli_w.dumps(data)


class File(Settings):
    """File-backed settings and configuration store using textile.toml and
    yarns.toml."""

    def __init__(self, config_dir: Path | None = None) -> None:
        self._config_dir = config_dir or Path(platformdirs.user_config_dir("textile"))
        self._textile_file = self._config_dir / "textile.toml"
        self._yarns_file = self._config_dir / "yarns.toml"
        self._ensure_default_configs()

    def _ensure_default_configs(self) -> None:
        """Ensure textile.toml exists on disk with default Skein and Loom
        configuration."""
        if not self._textile_file.exists():
            self._save_textile_settings(TextileSettings())

    def _load_textile_settings(self) -> TextileSettings:
        if self._textile_file.exists():
            try:
                return TextileSettings.from_toml(self._textile_file)
            except OSError, tomllib.TOMLDecodeError, ValueError:
                pass
        return TextileSettings()

    def _save_textile_settings(self, settings: TextileSettings) -> None:
        with contextlib.suppress(OSError):
            self._config_dir.mkdir(parents=True, exist_ok=True)
            tmp_file = self._textile_file.with_suffix(".tmp")
            content = tomli_w.dumps(settings.model_dump())
            tmp_file.write_text(content, encoding="utf-8")
            tmp_file.replace(self._textile_file)

    def load_skein_config(self) -> dict[str, Any]:
        settings = self._load_textile_settings()
        return settings.skein.model_dump()

    def save_skein_config(self, config: dict[str, Any]) -> None:
        settings = self._load_textile_settings()
        settings.skein = SkeinConfig.model_validate(config)
        self._save_textile_settings(settings)

    def load_disabled_yarns(self) -> set[str]:
        cfg = self.load_skein_config()
        return set(cfg.get("disabled_yarns", []))

    def save_disabled_yarns(self, disabled_yarns: set[str]) -> None:
        cfg = self.load_skein_config()
        cfg["disabled_yarns"] = sorted(disabled_yarns)
        self.save_skein_config(cfg)

    def load_loom_config(self) -> dict[str, Any]:
        settings = self._load_textile_settings()
        return settings.loom.model_dump()

    def save_loom_config(self, config: dict[str, Any]) -> None:
        settings = self._load_textile_settings()
        settings.loom = LoomConfig.model_validate(config)
        self._save_textile_settings(settings)

    def load_settings(self) -> dict[str, dict[str, Any]]:
        if self._yarns_file.exists():
            try:
                with self._yarns_file.open("rb") as f:
                    parsed = tomllib.load(f)
                    if isinstance(parsed, dict):
                        return {
                            k: dict(v) if isinstance(v, dict) else v
                            for k, v in parsed.items()
                        }
            except OSError, tomllib.TOMLDecodeError:
                pass
        return {}

    def save_settings(
        self,
        settings: dict[str, dict[str, Any]],
        schemas: dict[str, Any] | None = None,
    ) -> None:
        with contextlib.suppress(OSError, TypeError):
            self._config_dir.mkdir(parents=True, exist_ok=True)
            tmp_file = self._yarns_file.with_suffix(".tmp")
            content = (
                generate_documented_toml(schemas, current_settings=settings)
                if schemas
                else tomli_w.dumps(settings)
            )
            tmp_file.write_text(content, encoding="utf-8")
            tmp_file.replace(self._yarns_file)


__all__ = [
    "File",
    "dumps_toml",
    "generate_documented_toml",
]
