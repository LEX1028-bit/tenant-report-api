"""Fictional demo data: two small businesses and their orders. No real people or companies."""

from __future__ import annotations

import random
from datetime import date, timedelta

from . import security
from .app import create_app
from .db import Database

DEMO_PASSWORD = "demo-password-2026"  # local demo only

TENANTS = {
    "maple": ("Maple Bakery Co.", ["Sourdough loaf", "Croissant box", "Rye bread", "Fruit tart"]),
    "cedar": ("Cedar Books Ltd.", ["Hardcover novel", "Paperback", "Atlas", "Gift card"]),
}
REGIONS = ["North", "South", "East", "West"]
DEMO_USERS = [
    ("admin@maple.test", "maple", "admin"),
    ("manager@maple.test", "maple", "manager"),
    ("analyst@maple.test", "maple", "analyst"),
    ("admin@cedar.test", "cedar", "admin"),
    ("analyst@cedar.test", "cedar", "analyst"),
]


def seed(db: Database, iterations: int = security.DEFAULT_ITERATIONS, orders: int = 120) -> None:
    rng = random.Random(2026)
    for tenant_id, (name, products) in TENANTS.items():
        db.execute("INSERT INTO tenants (id, name) VALUES (?, ?)", (tenant_id, name))
        for _ in range(orders):
            day = date(2026, 1, 1) + timedelta(days=rng.randrange(365))
            qty = rng.randint(1, 20)
            revenue = qty * rng.randint(300, 4000)
            db.execute(
                "INSERT INTO orders (tenant_id, order_date, region, product, quantity, "
                "revenue_cents, cost_cents, customer_email) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    tenant_id,
                    day.isoformat(),
                    rng.choice(REGIONS),
                    rng.choice(products),
                    qty,
                    revenue,
                    int(revenue * rng.uniform(0.45, 1.05)),
                    f"customer{rng.randint(1, 60)}@example.com",
                ),
            )
    hashed = security.hash_password(DEMO_PASSWORD, iterations)
    for email, tenant_id, role in DEMO_USERS:
        db.execute(
            "INSERT INTO users (tenant_id, email, password_hash, roles) VALUES (?, ?, ?, ?)",
            (tenant_id, email, hashed, role),
        )


def demo_app():
    """Entry point for `uvicorn tenant_reports.seed:demo_app --factory`."""
    db = Database()
    seed(db)
    return create_app(db=db)
