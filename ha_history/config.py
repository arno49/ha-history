from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml


@dataclass(frozen=True)
class HomeAssistantConfig:
    url: str | None
    ssh_host: str | None
    config_path: str | None
    recorder_db_url: str


@dataclass(frozen=True)
class ExportConfig:
    output_dir: Path
    state_dir: Path
    compress_raw: bool
    include_events: bool
    include_attributes: bool


@dataclass(frozen=True)
class FiltersConfig:
    include_domains: tuple[str, ...]
    exclude_domains: tuple[str, ...]
    exclude_entity_patterns: tuple[str, ...]
    summary_key_sensors: dict[str, tuple[str, ...]]


@dataclass(frozen=True)
class AppConfig:
    timezone_name: str
    timezone: ZoneInfo
    root_dir: Path
    home_assistant: HomeAssistantConfig
    export: ExportConfig
    filters: FiltersConfig


def _resolve_path(root_dir: Path, value: str | None, default_name: str) -> Path:
    raw = value or default_name
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = (root_dir / path).resolve()
    return path


def build_config(raw: dict[str, Any], root_dir: str | Path) -> AppConfig:
    root_dir = Path(root_dir).expanduser().resolve()
    timezone_name = raw.get("timezone", "UTC")
    timezone = ZoneInfo(timezone_name)

    ha_raw = raw.get("home_assistant", {})
    export_raw = raw.get("export", {})
    filters_raw = raw.get("filters", {})

    home_assistant = HomeAssistantConfig(
        url=ha_raw.get("url"),
        ssh_host=ha_raw.get("ssh_host"),
        config_path=ha_raw.get("config_path"),
        recorder_db_url=ha_raw["recorder_db_url"],
    )

    export = ExportConfig(
        output_dir=_resolve_path(root_dir, export_raw.get("output_dir"), "exports"),
        state_dir=_resolve_path(root_dir, export_raw.get("state_dir"), "state"),
        compress_raw=bool(export_raw.get("compress_raw", True)),
        include_events=bool(export_raw.get("include_events", True)),
        include_attributes=bool(export_raw.get("include_attributes", True)),
    )

    summary_key_sensors = {
        category: tuple(entities)
        for category, entities in (filters_raw.get("summary_key_sensors") or {}).items()
    }
    filters = FiltersConfig(
        include_domains=tuple(filters_raw.get("include_domains", [])),
        exclude_domains=tuple(filters_raw.get("exclude_domains", [])),
        exclude_entity_patterns=tuple(filters_raw.get("exclude_entity_patterns", [])),
        summary_key_sensors=summary_key_sensors,
    )

    return AppConfig(
        timezone_name=timezone_name,
        timezone=timezone,
        root_dir=root_dir,
        home_assistant=home_assistant,
        export=export,
        filters=filters,
    )


def load_config(path: str | Path) -> AppConfig:
    config_path = Path(path).expanduser().resolve()
    raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    return build_config(raw, config_path.parent)


def ensure_runtime_dirs(config: AppConfig) -> None:
    config.export.output_dir.mkdir(parents=True, exist_ok=True)
    config.export.state_dir.mkdir(parents=True, exist_ok=True)
