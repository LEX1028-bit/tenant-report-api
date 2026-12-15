"""Date-range rules, tested at the boundaries (equivalence partitions + boundary values)."""

from datetime import date, timedelta

import pytest

from tenant_reports.reports import (
    MAX_SPAN_DAYS,
    build_rows,
    format_cents,
    span_days,
    totals,
    validate_range,
)

START = date(2026, 1, 1)


@pytest.mark.parametrize(
    ("days", "valid"),
    [
        (1, True),  # same start and end day
        (2, True),
        (MAX_SPAN_DAYS - 1, True),
        (MAX_SPAN_DAYS, True),  # upper boundary
        (MAX_SPAN_DAYS + 1, False),  # just over
    ],
)
def test_span_boundaries(days, valid):
    end = START + timedelta(days=days - 1)
    assert span_days(START, end) == days
    if valid:
        validate_range(START, end)
    else:
        with pytest.raises(ValueError, match="at most"):
            validate_range(START, end)


def test_reversed_range_is_rejected():
    with pytest.raises(ValueError, match="on or after"):
        validate_range(date(2026, 2, 1), date(2026, 1, 31))


@pytest.mark.parametrize(
    ("cents", "text"),
    [(0, "0.00"), (5, "0.05"), (100, "1.00"), (123456, "1234.56"), (-5, "-0.05"), (-500, "-5.00")],
)
def test_format_cents(cents, text):
    assert format_cents(cents) == text


def test_dates_on_both_ends_are_included(world):
    world.tenant("acme")
    for day in (date(2026, 3, 1), date(2026, 3, 15), date(2026, 3, 31), date(2026, 4, 1)):
        world.order("acme", day)
    rows = build_rows(world.db, "acme", date(2026, 3, 1), date(2026, 3, 31), ["order_date"])
    assert [r["order_date"] for r in rows] == ["2026-03-01", "2026-03-15", "2026-03-31"]


def test_rows_only_carry_requested_fields(world):
    world.tenant("acme")
    world.order("acme", START)
    (row,) = build_rows(world.db, "acme", START, START, ["product", "quantity"])
    assert set(row) == {"product", "quantity"}


def test_margin_can_be_negative(world):
    world.tenant("acme")
    world.order("acme", START, revenue=10_00, cost=12_50)
    (row,) = build_rows(world.db, "acme", START, START, ["margin"])
    assert row["margin"] == -2_50


def test_totals_only_include_visible_money():
    rows = [{"quantity": 2, "revenue": 1_50}, {"quantity": 3, "revenue": 2_25}]
    assert totals(rows, ["quantity", "revenue"]) == {"quantity": 5, "revenue": "3.75"}
    assert "cost" not in totals(rows, ["quantity", "revenue"])
