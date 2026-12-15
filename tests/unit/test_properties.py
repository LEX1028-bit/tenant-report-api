"""Property-based tests: rules that must hold for any data, not just hand-picked examples."""

import csv
import io
from datetime import date, timedelta

from hypothesis import given, settings
from hypothesis import strategies as st

from tenant_reports.db import Database
from tenant_reports.export import FORMULA_TRIGGERS, TEXT_FIELDS, to_csv
from tenant_reports.policy import ALL_FIELDS, ROLES, SENSITIVE_FIELDS, visible_fields
from tenant_reports.reports import build_rows, format_cents

orders = st.lists(
    st.tuples(
        st.sampled_from(["a", "b"]),  # tenant
        st.integers(min_value=0, max_value=60),  # day offset
        st.integers(min_value=0, max_value=10**7),  # revenue cents
    ),
    max_size=30,
)


@settings(max_examples=60, deadline=None)
@given(orders=orders, first=st.integers(0, 60), length=st.integers(1, 61))
def test_a_report_never_contains_another_tenants_rows(orders, first, length):
    db = Database()
    for tenant in ("a", "b"):
        db.execute("INSERT INTO tenants (id, name) VALUES (?, ?)", (tenant, tenant))
    for tenant, offset, revenue in orders:
        db.execute(
            "INSERT INTO orders (tenant_id, order_date, region, product, quantity, "
            "revenue_cents, cost_cents, customer_email) VALUES (?, ?, 'N', ?, 1, ?, 0, 'x@y.z')",
            (tenant, (date(2026, 1, 1) + timedelta(days=offset)).isoformat(), tenant, revenue),
        )
    start = date(2026, 1, 1) + timedelta(days=first)
    end = start + timedelta(days=length - 1)
    try:
        rows = build_rows(db, "a", start, end, ["product", "order_date", "revenue"])
    finally:
        db.close()

    assert all(r["product"] == "a" for r in rows)
    assert all(start.isoformat() <= r["order_date"] <= end.isoformat() for r in rows)
    expected = sum(rev for t, off, rev in orders if t == "a" and first <= off <= first + length - 1)
    assert sum(r["revenue"] for r in rows) == expected


@given(st.sets(st.sampled_from(sorted(ROLES)), min_size=1))
def test_sensitive_fields_need_a_privileged_role(roles):
    shown = set(visible_fields(roles)) & SENSITIVE_FIELDS
    assert bool(shown) == bool(roles & {"admin", "manager"})


@given(st.integers(min_value=-(10**12), max_value=10**12))
def test_money_formatting_round_trips(cents):
    assert round(float(format_cents(cents)) * 100) == cents


@given(st.text(alphabet=st.characters(blacklist_characters="\x00"), max_size=40))
def test_no_exported_text_cell_can_start_a_formula(text):
    fields = sorted(TEXT_FIELDS)
    out = to_csv([dict.fromkeys(fields, text)], fields)
    for row in list(csv.reader(io.StringIO(out)))[1:]:
        for cell in row:
            assert not cell.startswith(FORMULA_TRIGGERS)


def test_all_fields_are_known_to_policy():
    assert set(visible_fields(ROLES)) == set(ALL_FIELDS)
