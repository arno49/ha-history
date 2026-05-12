from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class ExportWindow:
    start: datetime
    end: datetime

    @property
    def iso_year(self) -> int:
        return self.start.isocalendar().year

    @property
    def iso_week(self) -> int:
        return self.start.isocalendar().week

    @property
    def week_label(self) -> str:
        return f"{self.iso_year}-W{self.iso_week:02d}"


def parse_reference_time(value: str | None, timezone: ZoneInfo) -> datetime:
    if not value:
        return datetime.now(timezone)

    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone)
    return parsed.astimezone(timezone)


def previous_week_window(reference: datetime, timezone: ZoneInfo) -> ExportWindow:
    local_reference = reference.astimezone(timezone)
    this_monday = (local_reference - timedelta(days=local_reference.weekday())).replace(
        hour=0,
        minute=0,
        second=0,
        microsecond=0,
    )
    start = this_monday - timedelta(days=7)
    return ExportWindow(start=start, end=this_monday)

