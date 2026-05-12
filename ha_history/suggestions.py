from __future__ import annotations

from collections import Counter
from datetime import datetime
from statistics import median
from typing import Any

from .filters import entity_domain
from .summary import CONTROLLABLE_DOMAINS, group_states
from .time_ranges import ExportWindow


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value)


def _service_for_activation(entity_id: str, state: str | None) -> tuple[str, dict[str, Any]]:
    domain = entity_domain(entity_id)
    if domain == "cover":
        if state == "open":
            return "cover.open_cover", {}
        return "cover.set_cover_position", {"position": 100}
    if domain == "climate":
        return "climate.turn_on", {}
    return f"{domain}.turn_on", {}


def _is_motion_entity(entity_id: str, records: list[dict[str, Any]]) -> bool:
    if entity_domain(entity_id) != "binary_sensor":
        return False
    if "motion" in entity_id or "occupancy" in entity_id or "presence" in entity_id:
        return True
    return any((record.get("attributes") or {}).get("device_class") in {"motion", "occupancy", "presence"} for record in records)


def _is_active(domain: str, state: str | None) -> bool:
    if state is None:
        return False
    if domain == "cover":
        return state not in {"closed", "closing"}
    if domain == "climate":
        return state not in {"off", "unavailable", "unknown"}
    return state in {"on", "open", "playing", "home", "heat", "cool", "fan_only", "dry", "armed_home", "armed_away", "armed_night", "triggered"}


def _activation_times(records: list[dict[str, Any]]) -> list[tuple[datetime, dict[str, Any]]]:
    activations: list[tuple[datetime, dict[str, Any]]] = []
    domain = entity_domain(records[0]["entity_id"]) if records else ""
    previous_state: str | None = None
    for record in records:
        current_dt = _parse_dt(record["last_updated"])
        current_state = record["state"]
        if current_dt and _is_active(domain, current_state) and not _is_active(domain, previous_state):
            activations.append((current_dt, record))
        previous_state = current_state
    return activations


def _bucket_label(hours: list[int]) -> str:
    start_hour = min(hours)
    end_hour = min(max(hours) + 1, 24)
    return f"{start_hour:02d}:00-{end_hour:02d}:00"


def _motion_driven_suggestions(grouped: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    suggestions: list[dict[str, Any]] = []
    motion_entities = {entity_id: records for entity_id, records in grouped.items() if _is_motion_entity(entity_id, records)}
    target_entities = {
        entity_id: records
        for entity_id, records in grouped.items()
        if entity_domain(entity_id) in CONTROLLABLE_DOMAINS - {"alarm_control_panel"}
    }

    for motion_entity, motion_records in motion_entities.items():
        motion_activations = _activation_times(motion_records)
        if not motion_activations:
            continue

        for target_entity, target_records in target_entities.items():
            if target_entity == motion_entity:
                continue

            target_activations = _activation_times(target_records)
            if not target_activations:
                continue

            matches: list[tuple[datetime, datetime]] = []
            target_index = 0
            for motion_time, _ in motion_activations:
                while target_index < len(target_activations) and target_activations[target_index][0] < motion_time:
                    target_index += 1
                if target_index >= len(target_activations):
                    break
                target_time, target_record = target_activations[target_index]
                delta_seconds = (target_time - motion_time).total_seconds()
                if 0 <= delta_seconds <= 180:
                    matches.append((motion_time, target_time))

            matched_days = {motion_time.date() for motion_time, _ in matches}
            if len(matches) < 4 or len(matched_days) < 3:
                continue

            hours = [motion_time.hour for motion_time, _ in matches]
            service, action_data = _service_for_activation(target_entity, target_records[0]["state"])
            confidence = min(0.95, round(0.55 + 0.04 * len(matches) + 0.03 * len(matched_days), 2))
            suggestions.append(
                {
                    "id": f"motion-{motion_entity.replace('.', '-')}-to-{target_entity.replace('.', '-')}",
                    "type": "automation_candidate",
                    "confidence": confidence,
                    "title": f"Activate {target_entity} when {motion_entity} turns on",
                    "trigger": {"entity_id": motion_entity, "to": "on"},
                    "conditions": [_bucket_label(hours), f"observed on {len(matched_days)} day(s)"],
                    "action": {
                        "service": service,
                        "target": target_entity,
                        "data": action_data,
                    },
                    "evidence": {
                        "matches": len(matches),
                        "days": len(matched_days),
                        "median_delay_seconds": int(median([(target - motion).total_seconds() for motion, target in matches])),
                    },
                }
            )

    return suggestions


def _scheduled_activation_suggestions(grouped: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    suggestions: list[dict[str, Any]] = []
    for entity_id, records in grouped.items():
        domain = entity_domain(entity_id)
        if domain not in CONTROLLABLE_DOMAINS - {"climate", "alarm_control_panel"}:
            continue

        activations = _activation_times(records)
        if len(activations) < 4:
            continue

        buckets: dict[int, list[datetime]] = {}
        for activation_time, _ in activations:
            bucket = activation_time.hour * 2 + activation_time.minute // 30
            buckets.setdefault(bucket, []).append(activation_time)

        best_bucket = None
        best_entries: list[datetime] = []
        for bucket, entries in buckets.items():
            distinct_days = {entry.date() for entry in entries}
            if len(entries) >= 4 and len(distinct_days) >= 4 and len(entries) > len(best_entries):
                best_bucket = bucket
                best_entries = entries

        if best_bucket is None:
            continue

        hours = [entry.hour for entry in best_entries]
        service, action_data = _service_for_activation(entity_id, records[0]["state"])
        confidence = min(0.9, round(0.5 + 0.03 * len(best_entries), 2))
        suggestions.append(
            {
                "id": f"schedule-{entity_id.replace('.', '-')}",
                "type": "automation_candidate",
                "confidence": confidence,
                "title": f"Schedule {entity_id} automatically",
                "trigger": {"platform": "time", "bucket_minutes": 30},
                "conditions": [_bucket_label(hours), f"observed on {len({entry.date() for entry in best_entries})} day(s)"],
                "action": {
                    "service": service,
                    "target": entity_id,
                    "data": action_data,
                },
                "evidence": {
                    "matches": len(best_entries),
                    "days": len({entry.date() for entry in best_entries}),
                },
            }
        )

    return suggestions


def _climate_target_suggestions(grouped: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    suggestions: list[dict[str, Any]] = []
    for entity_id, records in grouped.items():
        if entity_domain(entity_id) != "climate":
            continue

        target_entries: list[tuple[datetime, float]] = []
        previous_target: float | None = None
        for record in records:
            current_dt = _parse_dt(record["last_updated"])
            attributes = record.get("attributes") or {}
            target = attributes.get("temperature")
            try:
                numeric_target = float(target)
            except (TypeError, ValueError):
                continue
            if current_dt and numeric_target != previous_target:
                target_entries.append((current_dt, numeric_target))
                previous_target = numeric_target

        if len(target_entries) < 4:
            continue

        per_target: dict[float, list[datetime]] = {}
        for current_dt, target in target_entries:
            per_target.setdefault(target, []).append(current_dt)

        best_target = None
        best_entries: list[datetime] = []
        for target, entries in per_target.items():
            distinct_days = {entry.date() for entry in entries}
            if len(entries) >= 4 and len(distinct_days) >= 4 and len(entries) > len(best_entries):
                best_target = target
                best_entries = entries

        if best_target is None:
            continue

        hours = [entry.hour for entry in best_entries]
        confidence = min(0.88, round(0.52 + 0.03 * len(best_entries), 2))
        suggestions.append(
            {
                "id": f"climate-{entity_id.replace('.', '-')}-{str(best_target).replace('.', '-')}",
                "type": "automation_candidate",
                "confidence": confidence,
                "title": f"Set {entity_id} to {best_target:g} on a schedule",
                "trigger": {"platform": "time", "bucket_minutes": 60},
                "conditions": [_bucket_label(hours), f"observed on {len({entry.date() for entry in best_entries})} day(s)"],
                "action": {
                    "service": "climate.set_temperature",
                    "target": entity_id,
                    "data": {"temperature": best_target},
                },
                "evidence": {
                    "matches": len(best_entries),
                    "days": len({entry.date() for entry in best_entries}),
                },
            }
        )

    return suggestions


def generate_suggestions(
    states: list[dict[str, Any]],
    summary: dict[str, Any],
    window: ExportWindow,
) -> list[dict[str, Any]]:
    grouped = group_states(states)
    suggestions = []
    suggestions.extend(_motion_driven_suggestions(grouped))
    suggestions.extend(_scheduled_activation_suggestions(grouped))
    suggestions.extend(_climate_target_suggestions(grouped))

    seen_ids: set[str] = set()
    deduplicated: list[dict[str, Any]] = []
    for suggestion in sorted(suggestions, key=lambda item: item["confidence"], reverse=True):
        suggestion["week"] = window.week_label
        if suggestion["id"] in seen_ids:
            continue
        seen_ids.add(suggestion["id"])
        deduplicated.append(suggestion)
    return deduplicated

