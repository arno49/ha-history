from __future__ import annotations

import argparse
import gzip
import json
import os
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import AppConfig, ensure_runtime_dirs, load_config
from .filters import build_entity_filter
from .recorder import RecorderReader
from .suggestions import generate_suggestions
from .summary import build_summary
from .time_ranges import parse_reference_time, previous_week_window


def _write_json(path: Path, payload: Any, compress: bool = False, pretty: bool = True) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    suffix = "".join(path.suffixes)
    with tempfile.NamedTemporaryFile("wb", dir=path.parent, delete=False, suffix=suffix) as tmp:
        if compress:
            with gzip.GzipFile(fileobj=tmp, mode="wb") as gz_file:
                content = json.dumps(
                    payload,
                    ensure_ascii=False,
                    separators=(",", ":") if not pretty else None,
                    indent=2 if pretty else None,
                ).encode("utf-8")
                gz_file.write(content)
        else:
            content = json.dumps(
                payload,
                ensure_ascii=False,
                separators=(",", ":") if not pretty else None,
                indent=2 if pretty else None,
            ).encode("utf-8")
            tmp.write(content)
        temp_name = tmp.name
    os.replace(temp_name, path)


def _week_file_prefix(iso_week: int) -> str:
    return f"week-{iso_week:02d}"


def export_with_config(config: AppConfig, reference_time: str | None = None) -> dict[str, str]:
    ensure_runtime_dirs(config)

    reference = parse_reference_time(reference_time, config.timezone)
    window = previous_week_window(reference, config.timezone)
    entity_filter = build_entity_filter(config.filters)

    recorder = RecorderReader(config.home_assistant.recorder_db_url, config.timezone)
    exported = recorder.fetch_history(
        start=window.start,
        end=window.end,
        entity_filter=entity_filter,
        include_attributes=config.export.include_attributes,
        include_events=config.export.include_events,
    )

    raw_payload = {
        "meta": {
            "exported_at": datetime.now(config.timezone).isoformat(),
            "week": window.week_label,
            "source": "recorder",
            "timezone": config.timezone_name,
            "state_count": len(exported.states),
            "event_count": len(exported.events),
        },
        "range": {
            "start": window.start.isoformat(),
            "end": window.end.isoformat(),
        },
        "states": exported.states,
        "events": exported.events,
    }

    summary_payload = build_summary(exported.states, exported.events, config.filters, window)
    suggestions_payload = generate_suggestions(exported.states, summary_payload, window)

    year_dir = config.export.output_dir / str(window.iso_year)
    prefix = _week_file_prefix(window.iso_week)
    raw_name = f"{prefix}.raw.json.gz" if config.export.compress_raw else f"{prefix}.raw.json"
    raw_path = year_dir / raw_name
    summary_path = year_dir / f"{prefix}.summary.json"
    suggestions_path = year_dir / f"{prefix}.suggestions.json"
    last_success_path = config.export.state_dir / "last_success.json"

    _write_json(raw_path, raw_payload, compress=config.export.compress_raw, pretty=False)
    _write_json(summary_path, summary_payload)
    _write_json(suggestions_path, suggestions_payload)
    _write_json(
        last_success_path,
        {
            "exported_at": datetime.now(config.timezone).isoformat(),
            "week": window.week_label,
            "range": {
                "start": window.start.isoformat(),
                "end": window.end.isoformat(),
            },
            "raw_path": str(raw_path),
            "summary_path": str(summary_path),
            "suggestions_path": str(suggestions_path),
        },
    )

    return {
        "week": window.week_label,
        "range_start": window.start.isoformat(),
        "range_end": window.end.isoformat(),
        "raw_path": str(raw_path),
        "summary_path": str(summary_path),
        "suggestions_path": str(suggestions_path),
        "state_path": str(last_success_path),
    }


def export_week(config_path: str | Path, reference_time: str | None = None) -> dict[str, str]:
    config = load_config(config_path)
    return export_with_config(config, reference_time)


def main() -> int:
    parser = argparse.ArgumentParser(description="Export the previous week of Home Assistant history.")
    parser.add_argument("--config", required=True, help="Path to the YAML config file.")
    parser.add_argument(
        "--at",
        dest="reference_time",
        help="Reference time in ISO format. Defaults to current time in the configured timezone.",
    )
    args = parser.parse_args()

    result = export_week(args.config, args.reference_time)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0
