"""
textile.core.settings.model - Pydantic-settings schema mapping to textile.toml.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import Field
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    TomlConfigSettingsSource,
)

from textile.core.loom.settings import LoomConfig
from textile.core.skein.settings import SkeinConfig


class TextileSettings(BaseSettings):
    """Unified engine settings schema mapping to textile.toml."""

    model_config = SettingsConfigDict(
        env_prefix="TEXTILE_",
        env_nested_delimiter="__",
        extra="ignore",
    )

    skein: SkeinConfig = Field(default_factory=SkeinConfig)
    loom: LoomConfig = Field(default_factory=LoomConfig)

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        _ = (dotenv_settings, file_secret_settings)
        return (
            init_settings,
            env_settings,
            TomlConfigSettingsSource(settings_cls),
        )

    @classmethod
    def from_toml(cls, toml_path: Path) -> TextileSettings:
        """Instantiate settings bound directly to a target TOML file path."""

        class _InstanceSettings(cls):
            model_config = SettingsConfigDict(
                toml_file=toml_path,
                env_prefix="TEXTILE_",
                env_nested_delimiter="__",
                extra="ignore",
            )

        return _InstanceSettings()


__all__ = [
    "TextileSettings",
]
