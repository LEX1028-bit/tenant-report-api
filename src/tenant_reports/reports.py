"""Building report rows. Every query is scoped to one tenant."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Any

from .db import Database

MAX_SPAN_DAYS = 366
PREVIEW_LIMIT = 50
MONEY_FIELDS = frozenset({"revenue", "cost", "margin"})


def span_days(start: date, end: date) -> int:
    """Inclusive length of a date range: a single day counts as 1."""
    return (end - start).days + 1


def validate_range(start: date, end: date) -> None:
    if end < start:
        raise ValueError("end must be on or after start")
    if span_days(start, end) > MAX_SPAN_DAYS:
        raise ValueError(f"date range may cover at most {MAX_SPAN_DAYS} days")


def format_cents(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    cents = abs(cents)
    return f"{sign}{cents // 100}.{cents % 100:02d}"


def _full_row(r: Any) -> dict[str, Any]:
    return {
        "order_id": r["id"],
        "order_date": r["order_date"],
        "region": r["region"],
        "product": r["product"],
        "quantity": r["quantity"],
        "revenue": r["revenue_cents"],
        "cost": r["cost_cents"],
        "margin": r["revenue_cents"] - r["cost_cents"],
        "customer_email": r["customer_email"],
    }


def build_rows(
    db: Database, tenant_id: str, start: date, end: date, fields: Sequence[str]
) -> list[dict[str, Any]]:
    """Rows for one tenant, money kept in integer cents. Only the requested fields are returned."""
    validate_range(start, end)
    records = db.all(
        "SELECT * FROM orders WHERE tenant_id = ? AND order_date BETWEEN ? AND ? "
        "ORDER BY order_date, id",
        (tenant_id, start.isoformat(), end.isoformat()),
    )
    return [{f: full[f] for f in fields} for full in map(_full_row, records)]


def totals(rows: Sequence[dict[str, Any]], fields: Sequence[str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if "quantity" in fields:
        out["quantity"] = sum(r["quantity"] for r in rows)
    for money in ("revenue", "cost", "margin"):
        if money in fields:
            out[money] = format_cents(sum(r[money] for r in rows))
    return out


def present(rows: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Turn cents into decimal strings for output (no float rounding)."""
    return [
        {k: format_cents(v) if k in MONEY_FIELDS else v for k, v in row.items()} for row in rows
    ]
