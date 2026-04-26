"""Configuration loading. See SPEC.md § Configuration File."""

from __future__ import annotations

from typing import Any, Tuple, Type

from pydantic import Field
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict
from pydantic_settings.main import TomlConfigSettingsSource

_TOML_FILES = ["filescan.toml", "~/.config/filescan/config.toml"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="FILESCAN_")

    db: str = "filescan.db"
    model: str = "llava"
    workers: int = 2
    ollama_url: str = "http://localhost:11434"
    ollama_timeout: int = 300
    skip_extensions: list[str] = Field(default_factory=lambda: [".DS_Store", "Thumbs.db"])
    max_file_size_mb: int = 500

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: Type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        **kwargs: Any,
    ) -> Tuple[PydanticBaseSettingsSource, ...]:
        return (
            init_settings,
            env_settings,
            TomlConfigSettingsSource(settings_cls, toml_file=_TOML_FILES),
        )


def load_settings() -> Settings:
    return Settings()
