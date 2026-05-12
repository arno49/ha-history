from __future__ import annotations

import gzip
import json
import sqlite3
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from ha_history.exporter import export_week
from ha_history.time_ranges import previous_week_window


def _ts(dt: datetime) -> float:
    return dt.timestamp()


class ExporterTests(unittest.TestCase):
    def test_previous_week_window_uses_last_completed_week(self) -> None:
        tz = ZoneInfo("Europe/Moscow")
        reference = datetime(2026, 5, 12, 10, 0, tzinfo=tz)
        window = previous_week_window(reference, tz)
        self.assertEqual(window.start.isoformat(), "2026-05-04T00:00:00+03:00")
        self.assertEqual(window.end.isoformat(), "2026-05-11T00:00:00+03:00")
        self.assertEqual(window.week_label, "2026-W19")

    def test_export_pipeline_writes_raw_summary_and_suggestions(self) -> None:
        tz = ZoneInfo("Europe/Moscow")
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            db_path = root / "home-assistant_v2.db"
            self._create_sample_db(db_path, tz)

            config_path = root / "config.yaml"
            config_path.write_text(
                "\n".join(
                    [
                        "timezone: Europe/Moscow",
                        "home_assistant:",
                        f'  recorder_db_url: "sqlite:///{db_path}"',
                        "export:",
                        '  output_dir: "./exports"',
                        '  state_dir: "./state"',
                        "  compress_raw: true",
                        "  include_events: true",
                        "  include_attributes: true",
                        "filters:",
                        "  include_domains:",
                        "    - light",
                        "    - binary_sensor",
                        "  exclude_domains: []",
                        "  exclude_entity_patterns: []",
                        "  summary_key_sensors: {}",
                    ]
                ),
                encoding="utf-8",
            )

            result = export_week(config_path, "2026-05-12T10:00:00+03:00")

            raw_path = Path(result["raw_path"])
            summary_path = Path(result["summary_path"])
            suggestions_path = Path(result["suggestions_path"])
            state_path = Path(result["state_path"])

            self.assertTrue(raw_path.exists())
            self.assertTrue(summary_path.exists())
            self.assertTrue(suggestions_path.exists())
            self.assertTrue(state_path.exists())

            with gzip.open(raw_path, "rt", encoding="utf-8") as handle:
                raw_payload = json.load(handle)
            summary_payload = json.loads(summary_path.read_text(encoding="utf-8"))
            suggestions_payload = json.loads(suggestions_path.read_text(encoding="utf-8"))
            state_payload = json.loads(state_path.read_text(encoding="utf-8"))

            self.assertEqual(raw_payload["meta"]["week"], "2026-W19")
            self.assertEqual(result["range_start"], "2026-05-04T00:00:00+03:00")
            self.assertEqual(result["range_end"], "2026-05-11T00:00:00+03:00")
            self.assertEqual(state_payload["range"]["start"], "2026-05-04T00:00:00+03:00")
            self.assertEqual(state_payload["range"]["end"], "2026-05-11T00:00:00+03:00")
            self.assertIn("light.kitchen", summary_payload["entities"])
            self.assertTrue(any(item["id"].startswith("motion-binary_sensor-kitchen_motion") for item in suggestions_payload))

    def _create_sample_db(self, db_path: Path, tz: ZoneInfo) -> None:
        conn = sqlite3.connect(db_path)
        try:
            conn.executescript(
                """
                CREATE TABLE states_meta (
                    metadata_id INTEGER PRIMARY KEY,
                    entity_id TEXT NOT NULL
                );
                CREATE TABLE state_attributes (
                    attributes_id INTEGER PRIMARY KEY,
                    shared_attrs TEXT
                );
                CREATE TABLE states (
                    state_id INTEGER PRIMARY KEY,
                    metadata_id INTEGER NOT NULL,
                    attributes_id INTEGER,
                    state TEXT,
                    last_changed_ts REAL,
                    last_updated_ts REAL
                );
                CREATE TABLE event_types (
                    event_type_id INTEGER PRIMARY KEY,
                    event_type TEXT NOT NULL
                );
                CREATE TABLE event_data (
                    data_id INTEGER PRIMARY KEY,
                    shared_data TEXT
                );
                CREATE TABLE events (
                    event_id INTEGER PRIMARY KEY,
                    event_type_id INTEGER NOT NULL,
                    data_id INTEGER,
                    time_fired_ts REAL
                );
                """
            )

            conn.executemany(
                "INSERT INTO states_meta(metadata_id, entity_id) VALUES (?, ?)",
                [
                    (1, "binary_sensor.kitchen_motion"),
                    (2, "light.kitchen"),
                ],
            )
            conn.executemany(
                "INSERT INTO state_attributes(attributes_id, shared_attrs) VALUES (?, ?)",
                [
                    (1, json.dumps({"device_class": "motion"})),
                    (2, json.dumps({"brightness": 180})),
                ],
            )
            conn.execute("INSERT INTO event_types(event_type_id, event_type) VALUES (?, ?)", (1, "automation_triggered"))
            conn.execute(
                "INSERT INTO event_data(data_id, shared_data) VALUES (?, ?)",
                (1, json.dumps({"entity_id": "automation.morning_kitchen"})),
            )

            state_rows = []
            event_rows = []
            state_id = 1
            event_id = 1
            for day in range(5, 9):
                motion_off = datetime(2026, 5, day, 6, 59, tzinfo=tz)
                motion_on = datetime(2026, 5, day, 7, 0, tzinfo=tz)
                motion_reset = datetime(2026, 5, day, 7, 0, 20, tzinfo=tz)
                light_off = datetime(2026, 5, day, 6, 58, tzinfo=tz)
                light_on = datetime(2026, 5, day, 7, 1, tzinfo=tz)
                light_off_after = datetime(2026, 5, day, 7, 20, tzinfo=tz)

                state_rows.extend(
                    [
                        (state_id, 1, 1, "off", _ts(motion_off), _ts(motion_off)),
                        (state_id + 1, 1, 1, "on", _ts(motion_on), _ts(motion_on)),
                        (state_id + 2, 1, 1, "off", _ts(motion_reset), _ts(motion_reset)),
                        (state_id + 3, 2, 2, "off", _ts(light_off), _ts(light_off)),
                        (state_id + 4, 2, 2, "on", _ts(light_on), _ts(light_on)),
                        (state_id + 5, 2, 2, "off", _ts(light_off_after), _ts(light_off_after)),
                    ]
                )
                event_rows.append((event_id, 1, 1, _ts(light_on)))
                state_id += 6
                event_id += 1

            conn.executemany(
                "INSERT INTO states(state_id, metadata_id, attributes_id, state, last_changed_ts, last_updated_ts) VALUES (?, ?, ?, ?, ?, ?)",
                state_rows,
            )
            conn.executemany(
                "INSERT INTO events(event_id, event_type_id, data_id, time_fired_ts) VALUES (?, ?, ?, ?)",
                event_rows,
            )
            conn.commit()
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
