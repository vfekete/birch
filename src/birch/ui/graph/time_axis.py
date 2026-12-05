"""Labels for timeline times: “Day 3”, or a calendar date when the timeline has a start date."""

from __future__ import annotations

import math

from PySide6.QtCore import QDate, QDateTime, QTime

from birch.model.timeline import Timeline

TICK_STEPS = (1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000)
MIN_TICK_GAP = 70  # pixels between labelled ticks


def tick_step(pixels_per_unit: float, min_gap: float = MIN_TICK_GAP) -> int:
    """The smallest step whose ticks are at least min_gap pixels apart (room for a label)."""
    gap = max(min_gap, MIN_TICK_GAP)
    return next((step for step in TICK_STEPS if step * pixels_per_unit >= gap), TICK_STEPS[-1])


def ticks(first: float, last: float, step: int) -> list[int]:
    start = math.floor(first / step) * step
    return list(range(start, math.ceil(last) + step, step))


def start_date(timeline: Timeline) -> QDate | None:
    date = QDate.fromString(timeline.start_date, "yyyy-MM-dd") if timeline.start_date else QDate()
    return date if date.isValid() else None


def date_time_at(timeline: Timeline, time: float) -> QDateTime | None:
    """The calendar moment of a time; time 1 is the start date."""
    date = start_date(timeline)
    if date is None:
        return None
    offset = time - 1
    whole = math.floor(offset)
    fraction = offset - whole
    moment = QDateTime(date, QTime(0, 0))
    if timeline.unit == "hour":
        return moment.addSecs(round(offset * 3600))
    if timeline.unit == "day":
        return moment.addSecs(round(offset * 86400))
    if timeline.unit == "week":
        return moment.addSecs(round(offset * 7 * 86400))
    if timeline.unit == "month":
        moment = moment.addMonths(whole)
        return moment.addSecs(round(fraction * moment.date().daysInMonth() * 86400))
    moment = moment.addYears(whole)
    return moment.addSecs(round(fraction * moment.date().daysInYear() * 86400))


def number(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:g}"


def time_label(timeline: Timeline, time: float) -> str:
    moment = date_time_at(timeline, time)
    if moment is None:
        return f"{timeline.unit.capitalize()} {number(time)}"
    if timeline.unit == "hour":
        return moment.toString("d MMM yyyy, HH:mm")
    if timeline.unit in ("day", "week"):
        return moment.date().toString("d MMM yyyy")
    if timeline.unit == "month":
        return moment.date().toString("MMM yyyy")
    return moment.date().toString("yyyy")


def span_label(timeline: Timeline, start: float, end: float) -> str:
    """“Day 3 – Day 5”; the end is shown as the last unit the box covers."""
    last = end - 1 if float(end).is_integer() and end - start >= 1 else end
    if last <= start:
        return time_label(timeline, start)
    return f"{time_label(timeline, start)} – {time_label(timeline, last)}"
