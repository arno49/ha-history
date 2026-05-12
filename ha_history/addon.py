from __future__ import annotations

import json
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import AppConfig, build_config
from .exporter import export_with_config
from .time_ranges import previous_week_window


OPTIONS_PATH = Path("/data/options.json")
DEFAULT_POLL_INTERVAL_MINUTES = 15


def _system_timezone(
    env: dict[str, str] | None = None,
    timezone_file: Path = Path("/etc/timezone"),
    localtime_path: Path = Path("/etc/localtime"),
) -> str:
    source_env = env if env is not None else os.environ
    env_tz = source_env.get("TZ")
    if env_tz:
        return env_tz

    if timezone_file.exists():
        timezone_name = timezone_file.read_text(encoding="utf-8").strip()
        if timezone_name:
            return timezone_name

    if localtime_path.is_symlink():
        resolved = localtime_path.resolve()
        zoneinfo_root = Path("/usr/share/zoneinfo")
        try:
            return str(resolved.relative_to(zoneinfo_root))
        except ValueError:
            pass

    return "UTC"


def _sqlite_db_url(path: str) -> str:
    if path.startswith(("sqlite:///", "sqlite:////", "postgresql://", "postgres://")):
        return path
    normalized = Path(path)
    if not normalized.is_absolute():
        raise ValueError("recorder_db_path must be an absolute path inside the add-on container.")
    return f"sqlite:////{str(normalized).lstrip('/')}"


def _load_options(path: Path = OPTIONS_PATH) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _options_to_config(options: dict[str, Any]) -> AppConfig:
    timezone_name = (options.get("timezone") or "").strip() or _system_timezone()
    raw_config = {
        "timezone": timezone_name,
        "home_assistant": {
            "recorder_db_url": _sqlite_db_url(options["recorder_db_path"]),
        },
        "export": {
            "output_dir": options.get("output_dir", "/share/ha-history"),
            "state_dir": "/data/state",
            "compress_raw": bool(options.get("compress_raw", True)),
            "include_events": bool(options.get("include_events", True)),
            "include_attributes": bool(options.get("include_attributes", True)),
        },
        "filters": {
            "include_domains": options.get("include_domains", []),
            "exclude_domains": options.get("exclude_domains", []),
            "exclude_entity_patterns": options.get("exclude_entity_patterns", []),
            "summary_key_sensors": {
                "temperature": options.get("temperature_sensors", []),
                "humidity": options.get("humidity_sensors", []),
                "occupancy": options.get("occupancy_sensors", []),
            },
        },
    }
    return build_config(raw_config, Path("/data"))


def _last_exported_week(state_dir: Path) -> str | None:
    state = _last_export_state(state_dir)
    if not state:
        return None
    week = state.get("week")
    return week if isinstance(week, str) else None


def _last_export_state(state_dir: Path) -> dict[str, Any] | None:
    state_path = state_dir / "last_success.json"
    if not state_path.exists():
        return None
    payload = json.loads(state_path.read_text(encoding="utf-8"))
    return payload if isinstance(payload, dict) else None


def _log_export_locations(export_state: dict[str, Any]) -> None:
    raw_path = export_state.get("raw_path")
    summary_path = export_state.get("summary_path")
    suggestions_path = export_state.get("suggestions_path")
    if not all(isinstance(path, str) and path for path in (raw_path, summary_path, suggestions_path)):
        return

    export_dir = str(Path(raw_path).parent)
    print(f"Export files are available in: {export_dir}", flush=True)
    print(f"  raw: {raw_path}", flush=True)
    print(f"  summary: {summary_path}", flush=True)
    print(f"  suggestions: {suggestions_path}", flush=True)


def _current_due_window(config: AppConfig):
    reference = datetime.now(config.timezone)
    return previous_week_window(reference, config.timezone)


def _window_label_dates(window) -> str:
    return f"{window.start.date().isoformat()} -> {window.end.date().isoformat()}"


def export_if_due(config: AppConfig) -> bool:
    due_window = _current_due_window(config)
    due_week = due_window.week_label
    due_dates = _window_label_dates(due_window)
    last_state = _last_export_state(config.export.state_dir)
    last_week = _last_exported_week(config.export.state_dir)
    if due_week == last_week:
        print(
            f"No export needed. Latest completed week {due_week} ({due_dates}) is already exported.",
            flush=True,
        )
        if last_state:
            _log_export_locations(last_state)
        return False
    print(f"Exporting completed week {due_week} ({due_dates}).", flush=True)
    export_result = export_with_config(config)
    _log_export_locations(export_result)
    return True


def main() -> int:
    while True:
        options = _load_options()
        config = _options_to_config(options)
        print(f"Using timezone: {config.timezone_name}", flush=True)
        export_if_due(config)
        poll_interval_minutes = int(options.get("poll_interval_minutes", DEFAULT_POLL_INTERVAL_MINUTES))
        time.sleep(poll_interval_minutes * 60)


if __name__ == "__main__":
    raise SystemExit(main())
