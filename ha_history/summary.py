from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime
from statistics import mean
from typing import Any

from .config import FiltersConfig
from .filters import entity_domain
from .time_ranges import ExportWindow


ACTIVE_STATES = {
    "on",
    "open",
    "opening",
    "home",
    "playing",
    "heat",
    "cool",
    "fan_only",
    "dry",
    "armed_home",
    "armed_away",
    "armed_night",
    "triggered",
}

CONTROLLABLE_DOMAINS = {
    "light",
    "switch",
    "fan",
    "cover",
    "media_player",
    "humidifier",
    "climate",
    "alarm_control_panel",
}

MOTION_CLASSES = {"motion", "occupancy", "presence"}


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value)


def _state_is_active(domain: str, state: str | None) -> bool:
    if state is None:
        return False
    if domain == "cover":
        return state not in {"closed", "closing"}
    if domain == "climate":
        return state not in {"off", "unavailable", "unknown"}
    return state in ACTIVE_STATES


def _activation_transition(domain: str, previous: str | None, current: str | None) -> bool:
    return _state_is_active(domain, current) and not _state_is_active(domain, previous)


def _motion_entity(entity_id: str, records: list[dict[str, Any]]) -> bool:
    if entity_domain(entity_id) != "binary_sensor":
        return False
    if "motion" in entity_id or "occupancy" in entity_id or "presence" in entity_id:
        return True
    for record in records:
        device_class = (record.get("attributes") or {}).get("device_class")
        if device_class in MOTION_CLASSES:
            return True
    return False


def _numeric(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def group_states(states: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in states:
        grouped[record["entity_id"]].append(record)
    for records in grouped.values():
        records.sort(key=lambda item: item["last_updated"] or "")
    return dict(grouped)


def build_summary(
    states: list[dict[str, Any]],
    events: list[dict[str, Any]],
    filters: FiltersConfig,
    window: ExportWindow,
) -> dict[str, Any]:
    grouped = group_states(states)
    summary: dict[str, Any] = {
        "meta": {
            "week": window.week_label,
            "range": {
                "start": window.start.isoformat(),
                "end": window.end.isoformat(),
            },
        },
        "entities": {},
        "motions": {},
        "climate": {},
        "key_sensors": {},
        "events": {
            "counts": {},
            "automation_entities": {},
        },
    }

    for entity_id, records in grouped.items():
        domain = entity_domain(entity_id)
        state_changes = len(records)
        entity_summary: dict[str, Any] = {"state_changes": state_changes}

        if domain in CONTROLLABLE_DOMAINS:
            transitions: Counter[tuple[str | None, str | None, int]] = Counter()
            hourly_usage: Counter[int] = Counter()
            active_minutes = 0.0
            activations = 0

            for index, record in enumerate(records):
                current_state = record["state"]
                current_dt = _parse_dt(record["last_updated"])
                previous_state = records[index - 1]["state"] if index else None
                next_dt = _parse_dt(records[index + 1]["last_updated"]) if index + 1 < len(records) else window.end

                if current_dt and next_dt:
                    duration_seconds = max((next_dt - current_dt).total_seconds(), 0)
                    if _state_is_active(domain, current_state):
                        active_minutes += duration_seconds / 60
                    if previous_state is not None:
                        transitions[(previous_state, current_state, current_dt.hour)] += 1
                    if _activation_transition(domain, previous_state, current_state):
                        activations += 1
                        hourly_usage[current_dt.hour] += 1

            entity_summary.update(
                {
                    "activation_count": activations,
                    "total_active_minutes": round(active_minutes, 2),
                    "hourly_usage": {str(hour): count for hour, count in sorted(hourly_usage.items())},
                    "common_transitions": [
                        {"from": source, "to": target, "hour": hour, "count": count}
                        for (source, target, hour), count in transitions.most_common(5)
                    ],
                }
            )

        summary["entities"][entity_id] = entity_summary

        if _motion_entity(entity_id, records):
            motion_hours: Counter[int] = Counter()
            motion_weekdays: Counter[int] = Counter()
            trigger_count = 0

            for index, record in enumerate(records):
                previous_state = records[index - 1]["state"] if index else None
                current_state = record["state"]
                current_dt = _parse_dt(record["last_updated"])
                if current_dt and current_state == "on" and previous_state != "on":
                    trigger_count += 1
                    motion_hours[current_dt.hour] += 1
                    motion_weekdays[current_dt.weekday()] += 1

            summary["motions"][entity_id] = {
                "trigger_count": trigger_count,
                "hourly_distribution": {str(hour): count for hour, count in sorted(motion_hours.items())},
                "weekday_distribution": {str(day): count for day, count in sorted(motion_weekdays.items())},
            }

        if domain == "climate":
            setpoint_changes = 0
            target_counts: Counter[float] = Counter()
            hvac_mode_counts: Counter[str] = Counter()
            previous_target: float | None = None

            for record in records:
                attributes = record.get("attributes") or {}
                target_temp = _numeric(attributes.get("temperature"))
                if target_temp is not None:
                    target_counts[target_temp] += 1
                    if previous_target is not None and target_temp != previous_target:
                        setpoint_changes += 1
                    previous_target = target_temp
                hvac_mode = attributes.get("hvac_mode")
                if isinstance(hvac_mode, str):
                    hvac_mode_counts[hvac_mode] += 1

            summary["climate"][entity_id] = {
                "setpoint_changes": setpoint_changes,
                "common_targets": [target for target, _ in target_counts.most_common(3)],
                "hvac_modes": dict(hvac_mode_counts),
            }

    selected_entities = {
        entity_id
        for entities in filters.summary_key_sensors.values()
        for entity_id in entities
    }
    for category, entities in filters.summary_key_sensors.items():
        category_summary: dict[str, Any] = {}
        for entity_id in entities:
            records = grouped.get(entity_id, [])
            values = [_numeric(record["state"]) for record in records]
            numeric_values = [value for value in values if value is not None]
            if not numeric_values:
                continue
            category_summary[entity_id] = {
                "samples": len(numeric_values),
                "min": min(numeric_values),
                "max": max(numeric_values),
                "avg": round(mean(numeric_values), 3),
            }
        summary["key_sensors"][category] = category_summary

    event_counts = Counter(event["event_type"] for event in events)
    automation_entities: Counter[str] = Counter()
    for event in events:
        if event["event_type"] == "automation_triggered":
            entity_id = (event.get("data") or {}).get("entity_id")
            if isinstance(entity_id, str):
                automation_entities[entity_id] += 1

    summary["events"]["counts"] = dict(event_counts)
    summary["events"]["automation_entities"] = dict(automation_entities)
    summary["meta"]["selected_entities"] = len(selected_entities)

    return summary

