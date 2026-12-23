from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date
from typing import Literal

PERIOD_POLICY_VERSION = "calendar-v1"

_AUTOMATIC_CADENCES = frozenset({"monthly", "quarterly"})

PartialPeriodReason = Literal["partial_start", "partial_end", "partial_start_and_end"]


@dataclass(frozen=True, slots=True)
class FeePeriod:
    period_start: date
    period_end: date
    due_date: date


@dataclass(frozen=True, slots=True)
class PartialPeriod:
    period_start: date
    period_end: date
    reason: PartialPeriodReason


@dataclass(frozen=True, slots=True)
class PeriodCalculation:
    periods: list[FeePeriod]
    partial_periods: list[PartialPeriod]


def _month_start(year: int, month: int) -> date:
    return date(year, month, 1)


def _month_end(year: int, month: int) -> date:
    return date(year, month, calendar.monthrange(year, month)[1])


def _shift_month(year: int, month: int, offset: int) -> tuple[int, int]:
    index = year * 12 + (month - 1) + offset
    return index // 12, index % 12 + 1


def _current_and_next_bounds(cadence: str, as_of_date: date) -> list[tuple[date, date]]:
    if cadence == "monthly":
        current_start = _month_start(as_of_date.year, as_of_date.month)
        current_end = _month_end(as_of_date.year, as_of_date.month)
        next_year, next_month = _shift_month(as_of_date.year, as_of_date.month, 1)
        next_start = _month_start(next_year, next_month)
        next_end = _month_end(next_year, next_month)
        return [(current_start, current_end), (next_start, next_end)]

    quarter_index = (as_of_date.month - 1) // 3
    quarter_start_month = quarter_index * 3 + 1
    current_start = _month_start(as_of_date.year, quarter_start_month)
    current_end = _month_end(as_of_date.year, quarter_start_month + 2)
    next_year, next_start_month = _shift_month(as_of_date.year, quarter_start_month, 3)
    next_start = _month_start(next_year, next_start_month)
    next_end = _month_end(next_year, next_start_month + 2)
    return [(current_start, current_end), (next_start, next_end)]


def _is_fully_contained(
    period_start: date,
    period_end: date,
    start_date: date,
    end_date: date | None,
) -> bool:
    if period_start < start_date:
        return False
    return end_date is None or period_end <= end_date


def _partial_reason(
    *,
    period_start: date,
    period_end: date,
    start_date: date,
    end_date: date | None,
) -> PartialPeriodReason | None:
    starts_inside = period_start < start_date <= period_end
    ends_inside = end_date is not None and period_start <= end_date < period_end
    if starts_inside and ends_inside:
        return "partial_start_and_end"
    if starts_inside:
        return "partial_start"
    if ends_inside:
        return "partial_end"
    return None


def calculate_periods(
    *,
    cadence: str,
    start_date: date,
    end_date: date | None,
    due_day: int,
    as_of_date: date,
) -> PeriodCalculation:
    """Return eligible periods and an explicit explanation for partial periods.

    This function is pure: it performs no database or clock access. The
    workspace-local ``as_of_date`` is injected by the service boundary.
    """
    if cadence == "custom":
        return PeriodCalculation(periods=[], partial_periods=[])
    if cadence not in _AUTOMATIC_CADENCES:
        raise ValueError("Unsupported fee cadence.")
    if due_day < 1 or due_day > 28:
        raise ValueError("due_day must be between 1 and 28.")
    if end_date is not None and end_date < start_date:
        raise ValueError("end_date cannot be before start_date.")

    periods: list[FeePeriod] = []
    partial_periods: list[PartialPeriod] = []
    for period_start, period_end in _current_and_next_bounds(cadence, as_of_date):
        if _is_fully_contained(period_start, period_end, start_date, end_date):
            periods.append(
                FeePeriod(
                    period_start=period_start,
                    period_end=period_end,
                    due_date=date(period_start.year, period_start.month, due_day),
                )
            )
            continue
        reason = _partial_reason(
            period_start=period_start,
            period_end=period_end,
            start_date=start_date,
            end_date=end_date,
        )
        if reason is not None:
            partial_periods.append(
                PartialPeriod(
                    period_start=period_start,
                    period_end=period_end,
                    reason=reason,
                )
            )
    return PeriodCalculation(periods=periods, partial_periods=partial_periods)


def calculate_candidate_periods(
    *,
    cadence: str,
    start_date: date,
    end_date: date | None,
    due_day: int,
    as_of_date: date,
) -> list[FeePeriod]:
    """Compatibility wrapper returning only eligible periods."""
    return calculate_periods(
        cadence=cadence,
        start_date=start_date,
        end_date=end_date,
        due_day=due_day,
        as_of_date=as_of_date,
    ).periods
