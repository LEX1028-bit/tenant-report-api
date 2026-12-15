"""Who may see which report fields, and who may manage users."""

from __future__ import annotations

from collections.abc import Iterable

ALL_FIELDS: tuple[str, ...] = (
    "order_id",
    "order_date",
    "region",
    "product",
    "quantity",
    "revenue",
    "cost",
    "margin",
    "customer_email",
)

SENSITIVE_FIELDS = frozenset({"cost", "margin", "customer_email"})

ROLE_FIELDS: dict[str, frozenset[str]] = {
    "admin": frozenset(ALL_FIELDS),
    "manager": frozenset(ALL_FIELDS),
    "analyst": frozenset(ALL_FIELDS) - SENSITIVE_FIELDS,
}

ROLES = frozenset(ROLE_FIELDS)


def visible_fields(roles: Iterable[str]) -> tuple[str, ...]:
    """Union of what each role may see, in canonical column order. Unknown roles see nothing."""
    allowed: set[str] = set()
    for role in roles:
        allowed |= ROLE_FIELDS.get(role, frozenset())
    return tuple(f for f in ALL_FIELDS if f in allowed)


def can_manage_users(roles: Iterable[str]) -> bool:
    return "admin" in set(roles)
