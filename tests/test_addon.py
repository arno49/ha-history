from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from ha_history.addon import _log_export_locations, _options_to_config, _sqlite_db_url, _system_timezone


class AddonTests(unittest.TestCase):
    def test_sqlite_db_url_from_absolute_path(self) -> None:
        self.assertEqual(
            _sqlite_db_url("/homeassistant_config/home-assistant_v2.db"),
            "sqlite:////homeassistant_config/home-assistant_v2.db",
        )

    def test_options_are_mapped_to_runtime_config(self) -> None:
        options = {
            "timezone": "Europe/Moscow",
            "recorder_db_path": "/homeassistant_config/home-assistant_v2.db",
            "output_dir": "/share/ha-history",
            "compress_raw": True,
            "include_events": True,
            "include_attributes": True,
            "include_domains": ["light", "binary_sensor"],
            "exclude_domains": ["camera"],
            "exclude_entity_patterns": ["sensor.*_battery"],
            "temperature_sensors": ["sensor.bedroom_temperature"],
            "humidity_sensors": [],
            "occupancy_sensors": ["binary_sensor.hall_motion"],
        }

        config = _options_to_config(options)

        self.assertEqual(config.timezone_name, "Europe/Moscow")
        self.assertEqual(config.home_assistant.recorder_db_url, "sqlite:////homeassistant_config/home-assistant_v2.db")
        self.assertEqual(str(config.export.output_dir), "/share/ha-history")
        self.assertEqual(config.filters.summary_key_sensors["temperature"], ("sensor.bedroom_temperature",))
        self.assertEqual(config.filters.summary_key_sensors["occupancy"], ("binary_sensor.hall_motion",))

    def test_system_timezone_prefers_env(self) -> None:
        self.assertEqual(_system_timezone(env={"TZ": "Europe/Berlin"}), "Europe/Berlin")

    def test_system_timezone_reads_timezone_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            timezone_file = Path(temp_dir) / "timezone"
            timezone_file.write_text("America/New_York\n", encoding="utf-8")
            self.assertEqual(
                _system_timezone(env={}, timezone_file=timezone_file, localtime_path=Path(temp_dir) / "localtime"),
                "America/New_York",
            )

    def test_system_timezone_falls_back_to_utc(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            self.assertEqual(
                _system_timezone(env={}, timezone_file=Path(temp_dir) / "timezone", localtime_path=Path(temp_dir) / "localtime"),
                "UTC",
            )

    def test_log_export_locations_prints_paths(self) -> None:
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            _log_export_locations(
                {
                    "raw_path": "/share/ha-history/2026/week-19.raw.json.gz",
                    "summary_path": "/share/ha-history/2026/week-19.summary.json",
                    "suggestions_path": "/share/ha-history/2026/week-19.suggestions.json",
                }
            )
        output = buffer.getvalue()
        self.assertIn("Export files are available in: /share/ha-history/2026", output)
        self.assertIn("raw: /share/ha-history/2026/week-19.raw.json.gz", output)
        self.assertIn("summary: /share/ha-history/2026/week-19.summary.json", output)
        self.assertIn("suggestions: /share/ha-history/2026/week-19.suggestions.json", output)


if __name__ == "__main__":
    unittest.main()
