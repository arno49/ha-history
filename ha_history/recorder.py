from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from .filters import EntityFilter, entity_domain


def _parse_sqlite_db_path(db_url: str) -> Path:
    if db_url.startswith("sqlite:////"):
        return Path("/" + db_url.removeprefix("sqlite:////")).resolve()
    if db_url.startswith("sqlite:///"):
        return Path(db_url.removeprefix("sqlite:///")).expanduser().resolve()
    if db_url.startswith("postgresql://") or db_url.startswith("postgres://"):
        raise NotImplementedError("PostgreSQL recorder support is not implemented yet.")
    return Path(db_url).expanduser().resolve()


def _json_loads(value: Any) -> Any:
    if value in (None, "", b""):
        return {}
    if isinstance(value, (dict, list)):
        return value
    if isinstance(value, bytes):
        value = value.decode("utf-8")
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return {}


def _timestamp_to_iso(value: Any, timezone_name: ZoneInfo) -> str | None:
    if value is None:
        return None
    dt = datetime.fromtimestamp(float(value), tz=timezone.utc).astimezone(timezone_name)
    return dt.isoformat()


@dataclass(frozen=True)
class RecorderExport:
    states: list[dict[str, Any]]
    events: list[dict[str, Any]]


class RecorderReader:
    def __init__(self, db_url: str, timezone_name: ZoneInfo) -> None:
        self.db_path = _parse_sqlite_db_path(db_url)
        self.timezone_name = timezone_name

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        return connection

    @staticmethod
    def _has_table(connection: sqlite3.Connection, table_name: str) -> bool:
        row = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
            (table_name,),
        ).fetchone()
        return row is not None

    @staticmethod
    def _table_columns(connection: sqlite3.Connection, table_name: str) -> set[str]:
        rows = connection.execute(f"PRAGMA table_info({table_name})").fetchall()
        return {row["name"] for row in rows}

    def _build_states_query(self, connection: sqlite3.Connection) -> str:
        state_columns = self._table_columns(connection, "states")
        join_parts: list[str] = []

        if "metadata_id" in state_columns and self._has_table(connection, "states_meta"):
            entity_expr = "sm.entity_id"
            join_parts.append("JOIN states_meta sm ON s.metadata_id = sm.metadata_id")
        elif "entity_id" in state_columns:
            entity_expr = "s.entity_id"
        else:
            raise RuntimeError("Unsupported Home Assistant recorder schema: states.entity_id is unavailable.")

        attributes_expr = "'{}'"
        if "attributes_id" in state_columns and self._has_table(connection, "state_attributes"):
            attributes_columns = self._table_columns(connection, "state_attributes")
            if "shared_attrs" in attributes_columns:
                attributes_expr = "sa.shared_attrs"
                join_parts.append("LEFT JOIN state_attributes sa ON s.attributes_id = sa.attributes_id")
            elif "attributes" in attributes_columns:
                attributes_expr = "sa.attributes"
                join_parts.append("LEFT JOIN state_attributes sa ON s.attributes_id = sa.attributes_id")
        elif "attributes" in state_columns:
            attributes_expr = "s.attributes"

        last_changed_expr = "s.last_changed_ts" if "last_changed_ts" in state_columns else "strftime('%s', s.last_changed)"
        last_updated_expr = "s.last_updated_ts" if "last_updated_ts" in state_columns else "strftime('%s', s.last_updated)"
        order_expr = "s.state_id" if "state_id" in state_columns else "rowid"

        joins = " ".join(join_parts)
        return f"""
            SELECT
                {entity_expr} AS entity_id,
                s.state AS state,
                {last_changed_expr} AS last_changed_ts,
                {last_updated_expr} AS last_updated_ts,
                {attributes_expr} AS attributes_json
            FROM states s
            {joins}
            WHERE {last_updated_expr} >= ?
              AND {last_updated_expr} < ?
            ORDER BY entity_id, {last_updated_expr}, {order_expr}
        """

    def _build_events_query(self, connection: sqlite3.Connection) -> str:
        event_columns = self._table_columns(connection, "events")
        join_parts: list[str] = []

        if "event_type_id" in event_columns and self._has_table(connection, "event_types"):
            event_type_expr = "et.event_type"
            join_parts.append("JOIN event_types et ON e.event_type_id = et.event_type_id")
        elif "event_type" in event_columns:
            event_type_expr = "e.event_type"
        else:
            raise RuntimeError("Unsupported Home Assistant recorder schema: events.event_type is unavailable.")

        event_data_expr = "'{}'"
        if "data_id" in event_columns and self._has_table(connection, "event_data"):
            data_columns = self._table_columns(connection, "event_data")
            if "shared_data" in data_columns:
                event_data_expr = "ed.shared_data"
                join_parts.append("LEFT JOIN event_data ed ON e.data_id = ed.data_id")
            elif "event_data" in data_columns:
                event_data_expr = "ed.event_data"
                join_parts.append("LEFT JOIN event_data ed ON e.data_id = ed.data_id")
        elif "event_data" in event_columns:
            event_data_expr = "e.event_data"

        time_fired_expr = "e.time_fired_ts" if "time_fired_ts" in event_columns else "strftime('%s', e.time_fired)"
        order_expr = "e.event_id" if "event_id" in event_columns else "rowid"

        joins = " ".join(join_parts)
        return f"""
            SELECT
                {event_type_expr} AS event_type,
                {time_fired_expr} AS time_fired_ts,
                {event_data_expr} AS event_data_json
            FROM events e
            {joins}
            WHERE {time_fired_expr} >= ?
              AND {time_fired_expr} < ?
            ORDER BY {time_fired_expr}, {order_expr}
        """

    def fetch_history(
        self,
        start: datetime,
        end: datetime,
        entity_filter: EntityFilter,
        include_attributes: bool,
        include_events: bool,
    ) -> RecorderExport:
        start_ts = start.timestamp()
        end_ts = end.timestamp()

        with self._connect() as connection:
            states_query = self._build_states_query(connection)
            state_rows = connection.execute(states_query, (start_ts, end_ts)).fetchall()

            states: list[dict[str, Any]] = []
            for row in state_rows:
                entity_id = row["entity_id"]
                if not entity_id or not entity_filter.matches(entity_id):
                    continue

                attributes = _json_loads(row["attributes_json"]) if include_attributes else {}
                states.append(
                    {
                        "entity_id": entity_id,
                        "domain": entity_domain(entity_id),
                        "state": row["state"],
                        "last_changed": _timestamp_to_iso(row["last_changed_ts"], self.timezone_name),
                        "last_updated": _timestamp_to_iso(row["last_updated_ts"], self.timezone_name),
                        "attributes": attributes,
                    }
                )

            events: list[dict[str, Any]] = []
            if include_events and self._has_table(connection, "events"):
                events_query = self._build_events_query(connection)
                event_rows = connection.execute(events_query, (start_ts, end_ts)).fetchall()
                for row in event_rows:
                    events.append(
                        {
                            "event_type": row["event_type"],
                            "time_fired": _timestamp_to_iso(row["time_fired_ts"], self.timezone_name),
                            "data": _json_loads(row["event_data_json"]),
                        }
                    )

        return RecorderExport(states=states, events=events)

