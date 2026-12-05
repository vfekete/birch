"""Labels for timeline times: “Day 3”, or a calendar date when the timeline has a start date."""

from __future__ import annotations

import math

from PySide6.QtCore import QDate, QDateTime, QTime

from birch.model.timeline import Timeline

TICK_STEPS = (1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000)
MIN_TICK_GAP = 70  # pixels between labelled ticks
MS_PER_DAY = 86_400_000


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
        return moment.addMSecs(round(offset * 3_600_000))
    if timeline.unit == "day":
        return moment.addMSecs(round(offset * MS_PER_DAY))
    if timeline.unit == "week":
        return moment.addMSecs(round(offset * 7 * MS_PER_DAY))
    if timeline.unit == "month":
        moment = moment.addMonths(whole)
        return moment.addMSecs(round(fraction * moment.date().daysInMonth() * MS_PER_DAY))
    moment = moment.addYears(whole)
    return moment.addMSecs(round(fraction * moment.date().daysInYear() * MS_PER_DAY))


DAYS_PER_UNIT = {"hour": 1 / 24, "day": 1.0, "week": 7.0, "month": 365.2425 / 12, "year": 365.2425}
TIME_DECIMALS = 9
SNAP = 1e-6  # a converted time this close to a whole unit is that unit: day 109 stays 109 after a round trip


def time_of_moment(timeline: Timeline, moment: QDateTime) -> float:
    """The inverse of date_time_at: the time (in the timeline's unit) of a calendar moment."""
    start = QDateTime(start_date(timeline), QTime(0, 0))
    milliseconds = start.msecsTo(moment)
    if timeline.unit in ("hour", "day", "week"):
        return 1 + milliseconds / (DAYS_PER_UNIT[timeline.unit] * MS_PER_DAY)
    step = (lambda count: start.addMonths(count)) if timeline.unit == "month" else (lambda count: start.addYears(count))
    whole = math.floor(milliseconds / (DAYS_PER_UNIT[timeline.unit] * MS_PER_DAY))
    while step(whole) > moment:
        whole -= 1
    while step(whole + 1) <= moment:
        whole += 1
    length = step(whole).msecsTo(step(whole + 1))
    return 1 + whole + step(whole).msecsTo(moment) / length


def convert_time(timeline: Timeline, time: float, unit: str) -> float:
    """The same moment in another unit: through the calendar with a start date, else by average lengths."""
    moment = date_time_at(timeline, time)
    if moment is not None:
        converted = time_of_moment(Timeline(unit=unit, start_date=timeline.start_date), moment)
    else:
        converted = 1 + (time - 1) * DAYS_PER_UNIT[timeline.unit] / DAYS_PER_UNIT[unit]
    converted = round(converted, TIME_DECIMALS)
    return float(round(converted)) if abs(converted - round(converted)) < SNAP else converted


def change_unit(timeline: Timeline, unit: str) -> None:
    """Every box keeps its place in time; only the unit of the numbers changes."""
    if unit == timeline.unit:
        return
    for node in timeline.nodes:
        node.start, node.end = convert_time(timeline, node.start, unit), convert_time(timeline, node.end, unit)
    timeline.unit = unit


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
