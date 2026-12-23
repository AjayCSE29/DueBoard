from __future__ import annotations

from datetime import date

import pytest

from app.domain.fees.periods import (
    PERIOD_POLICY_VERSION,
    FeePeriod,
    calculate_candidate_periods,
    calculate_periods,
)


def _periods(
    *,
    cadence: str = "monthly",
    start_date: date = date(2026, 1, 1),
    end_date: date | None = None,
    due_day: int = 5,
    as_of_date: date,
) -> list[FeePeriod]:
    return calculate_candidate_periods(
        cadence=cadence,
        start_date=start_date,
        end_date=end_date,
        due_day=due_day,
        as_of_date=as_of_date,
    )


@pytest.mark.parametrize(
    ("as_of_date", "expected_end"),
    [
        (date(2027, 1, 15), date(2027, 1, 31)),
        (date(2027, 2, 15), date(2027, 2, 28)),
        (date(2027, 3, 15), date(2027, 3, 31)),
        (date(2027, 4, 15), date(2027, 4, 30)),
        (date(2027, 5, 15), date(2027, 5, 31)),
        (date(2027, 6, 15), date(2027, 6, 30)),
        (date(2027, 7, 15), date(2027, 7, 31)),
        (date(2027, 8, 15), date(2027, 8, 31)),
        (date(2027, 9, 15), date(2027, 9, 30)),
        (date(2027, 10, 15), date(2027, 10, 31)),
        (date(2027, 11, 15), date(2027, 11, 30)),
        (date(2027, 12, 15), date(2027, 12, 31)),
    ],
)
def test_monthly_period_uses_every_calendar_month_length(
    as_of_date: date,
    expected_end: date,
) -> None:
    periods = _periods(as_of_date=as_of_date)
    assert periods[0].period_start == as_of_date.replace(day=1)
    assert periods[0].period_end == expected_end


def test_february_leap_year() -> None:
    periods = _periods(start_date=date(2028, 1, 1), as_of_date=date(2028, 2, 10))
    assert periods[0].period_start == date(2028, 2, 1)
    assert periods[0].period_end == date(2028, 2, 29)

    common_year = _periods(start_date=date(2027, 1, 1), as_of_date=date(2027, 2, 10))
    assert common_year[0].period_end == date(2027, 2, 28)


def test_quarter_and_year_boundaries() -> None:
    periods = _periods(
        cadence="quarterly",
        start_date=date(2026, 1, 1),
        as_of_date=date(2026, 11, 15),
    )
    assert [(period.period_start, period.period_end) for period in periods] == [
        (date(2026, 10, 1), date(2026, 12, 31)),
        (date(2027, 1, 1), date(2027, 3, 31)),
    ]


@pytest.mark.parametrize(
    ("cadence", "as_of_date", "expected"),
    [
        (
            "monthly",
            date(2026, 1, 15),
            [
                (date(2026, 1, 1), date(2026, 1, 31), date(2026, 1, 5)),
                (date(2026, 2, 1), date(2026, 2, 28), date(2026, 2, 5)),
            ],
        ),
        (
            "quarterly",
            date(2026, 2, 15),
            [
                (date(2026, 1, 1), date(2026, 3, 31), date(2026, 1, 5)),
                (date(2026, 4, 1), date(2026, 6, 30), date(2026, 4, 5)),
            ],
        ),
    ],
)
def test_monthly_and_quarterly_due_dates(
    cadence: str,
    as_of_date: date,
    expected: list[tuple[date, date, date]],
) -> None:
    periods = _periods(cadence=cadence, as_of_date=as_of_date)
    assert [(p.period_start, p.period_end, p.due_date) for p in periods] == expected


def test_due_day_bounds_inside_first_month() -> None:
    first = _periods(due_day=1, as_of_date=date(2026, 5, 10))
    last = _periods(due_day=28, as_of_date=date(2026, 5, 10))
    assert first[0].due_date == date(2026, 5, 1)
    assert last[0].due_date == date(2026, 5, 28)

    quarterly = _periods(cadence="quarterly", due_day=28, as_of_date=date(2026, 5, 10))
    assert quarterly[0].due_date == date(2026, 4, 28)


def test_start_on_the_first_includes_current_period() -> None:
    periods = _periods(start_date=date(2026, 1, 1), as_of_date=date(2026, 1, 15))
    assert periods[0].period_start == date(2026, 1, 1)


def test_mid_month_start_skips_partial_current_period() -> None:
    periods = _periods(start_date=date(2026, 1, 10), as_of_date=date(2026, 1, 15))
    assert [(period.period_start, period.period_end) for period in periods] == [
        (date(2026, 2, 1), date(2026, 2, 28))
    ]


def test_mid_quarter_start_skips_partial_current_quarter() -> None:
    periods = _periods(
        cadence="quarterly",
        start_date=date(2026, 2, 15),
        as_of_date=date(2026, 2, 20),
    )
    assert [(period.period_start, period.period_end) for period in periods] == [
        (date(2026, 4, 1), date(2026, 6, 30))
    ]


def test_mid_month_end_skips_partial_last_period() -> None:
    periods = _periods(
        start_date=date(2025, 12, 1),
        end_date=date(2026, 3, 15),
        as_of_date=date(2026, 3, 1),
    )
    assert periods == []


def test_end_exactly_on_period_boundary_is_included() -> None:
    periods = _periods(
        start_date=date(2026, 1, 1),
        end_date=date(2026, 3, 31),
        as_of_date=date(2026, 3, 1),
    )
    assert [(period.period_start, period.period_end) for period in periods] == [
        (date(2026, 3, 1), date(2026, 3, 31)),
    ]


def test_open_ended_structure_uses_horizon_only() -> None:
    periods = _periods(start_date=date(2026, 1, 1), as_of_date=date(2026, 6, 15))
    assert len(periods) == 2
    assert periods[0].period_start == date(2026, 6, 1)
    assert periods[1].period_start == date(2026, 7, 1)


def test_future_start_returns_no_period() -> None:
    periods = _periods(start_date=date(2026, 5, 1), as_of_date=date(2026, 1, 15))
    assert periods == []


def test_current_and_next_periods_never_overlap() -> None:
    for cadence in ("monthly", "quarterly"):
        periods = _periods(
            cadence=cadence,
            start_date=date(2026, 1, 1),
            as_of_date=date(2026, 2, 15),
        )
        assert len(periods) == 2
        assert periods[0].period_end < periods[1].period_start
        assert periods == sorted(periods, key=lambda period: period.period_start)


def test_custom_cadence_returns_no_periods() -> None:
    assert _periods(cadence="custom", as_of_date=date(2026, 1, 15)) == []


@pytest.mark.parametrize(
    ("cadence", "due_day", "start_date", "end_date"),
    [
        ("weekly", 5, date(2026, 1, 1), None),
        ("monthly", 0, date(2026, 1, 1), None),
        ("monthly", 29, date(2026, 1, 1), None),
        ("monthly", 5, date(2026, 3, 1), date(2026, 2, 1)),
        ("quarterly", 32, date(2026, 1, 1), None),
    ],
)
def test_invalid_inputs_raise(
    cadence: str,
    due_day: int,
    start_date: date,
    end_date: date | None,
) -> None:
    with pytest.raises(ValueError):
        _periods(
            cadence=cadence,
            due_day=due_day,
            start_date=start_date,
            end_date=end_date,
            as_of_date=date(2026, 1, 15),
        )


def test_policy_version_is_stable() -> None:
    assert PERIOD_POLICY_VERSION == "calendar-v1"


def test_partial_start_is_reported_explicitly() -> None:
    calculation = calculate_periods(
        cadence="monthly",
        start_date=date(2026, 1, 10),
        end_date=None,
        due_day=5,
        as_of_date=date(2026, 1, 15),
    )
    assert [(item.period_start, item.period_end) for item in calculation.periods] == [
        (date(2026, 2, 1), date(2026, 2, 28))
    ]
    assert [
        (item.period_start, item.period_end, item.reason) for item in calculation.partial_periods
    ] == [(date(2026, 1, 1), date(2026, 1, 31), "partial_start")]


def test_partial_end_is_reported_explicitly() -> None:
    calculation = calculate_periods(
        cadence="monthly",
        start_date=date(2025, 12, 1),
        end_date=date(2026, 3, 15),
        due_day=5,
        as_of_date=date(2026, 3, 1),
    )
    assert calculation.periods == []
    assert [
        (item.period_start, item.period_end, item.reason) for item in calculation.partial_periods
    ] == [(date(2026, 3, 1), date(2026, 3, 31), "partial_end")]


def test_partial_start_and_end_in_same_period_are_reported() -> None:
    calculation = calculate_periods(
        cadence="monthly",
        start_date=date(2026, 1, 10),
        end_date=date(2026, 1, 20),
        due_day=5,
        as_of_date=date(2026, 1, 15),
    )
    assert calculation.periods == []
    assert [
        (item.period_start, item.period_end, item.reason) for item in calculation.partial_periods
    ] == [(date(2026, 1, 1), date(2026, 1, 31), "partial_start_and_end")]


def test_complete_periods_have_no_partial_explanations() -> None:
    calculation = calculate_periods(
        cadence="monthly",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 3, 31),
        due_day=5,
        as_of_date=date(2026, 3, 1),
    )
    assert [(item.period_start, item.period_end) for item in calculation.periods] == [
        (date(2026, 3, 1), date(2026, 3, 31))
    ]
    assert calculation.partial_periods == []


def test_custom_cadence_has_no_partial_explanations() -> None:
    calculation = calculate_periods(
        cadence="custom",
        start_date=date(2026, 1, 10),
        end_date=None,
        due_day=5,
        as_of_date=date(2026, 1, 15),
    )
    assert calculation.periods == []
    assert calculation.partial_periods == []
