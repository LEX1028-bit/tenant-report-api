"""Shared fixtures and test-data builders.

Markers come from the folder a test lives in (unit/, api/, system/), so `pytest -m unit`
selects one layer of the pyramid without decorating every test.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tenant_reports import security
from tenant_reports.app import create_app
from tenant_reports.clock import FrozenClock
from tenant_reports.db import Database
from tenant_reports.mailer import OutboxMailer

FAST_ITERATIONS = 1_000  # real default is 310k; tests only need correctness
PASSWORD = "correct-horse-battery"


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        layer = Path(str(item.fspath)).parent.name
        if layer in {"unit", "api", "system"}:
            item.add_marker(getattr(pytest.mark, layer))


@dataclass
class World:
    """Builds tenants, users and orders directly in the database."""

    db: Database
    _order_seq: int = field(default=0)

    def tenant(self, tenant_id: str, name: str | None = None) -> str:
        self.db.execute(
            "INSERT INTO tenants (id, name) VALUES (?, ?)", (tenant_id, name or tenant_id.title())
        )
        return tenant_id

    def user(self, email: str, tenant_id: str, *roles: str, password: str = PASSWORD) -> int:
        return self.db.execute(
            "INSERT INTO users (tenant_id, email, password_hash, roles) VALUES (?, ?, ?, ?)",
            (
                tenant_id,
                email,
                security.hash_password(password, FAST_ITERATIONS),
                ",".join(roles or ("analyst",)),
            ),
        )

    def order(
        self,
        tenant_id: str,
        day: date,
        *,
        revenue: int = 10_00,
        cost: int = 6_00,
        quantity: int = 1,
        product: str = "Widget",
        region: str = "North",
        customer: str = "buyer@example.com",
    ) -> int:
        return self.db.execute(
            "INSERT INTO orders (tenant_id, order_date, region, product, quantity, "
            "revenue_cents, cost_cents, customer_email) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (tenant_id, day.isoformat(), region, product, quantity, revenue, cost, customer),
        )


@pytest.fixture
def clock() -> FrozenClock:
    return FrozenClock()


@pytest.fixture
def db() -> Iterator[Database]:
    database = Database()
    yield database
    database.close()


@pytest.fixture
def mailer() -> OutboxMailer:
    return OutboxMailer()


@pytest.fixture
def world(db: Database) -> World:
    return World(db)


@pytest.fixture
def client(db: Database, clock: FrozenClock, mailer: OutboxMailer) -> TestClient:
    app = create_app(db=db, clock=clock, mailer=mailer, password_iterations=FAST_ITERATIONS)
    return TestClient(app)


def login(client: TestClient, email: str, password: str = PASSWORD) -> dict[str, str]:
    response = client.post("/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
def two_tenants(world: World) -> World:
    """Acme and Globex, each with one user per role and a few orders in January 2026."""
    for tenant in ("acme", "globex"):
        world.tenant(tenant)
        for role in ("admin", "manager", "analyst"):
            world.user(f"{role}@{tenant}.test", tenant, role)
    world.order(
        "acme",
        date(2026, 1, 5),
        revenue=100_00,
        cost=40_00,
        quantity=2,
        product="Acme anvil",
        customer="acme.buyer1@example.com",
    )
    world.order(
        "acme",
        date(2026, 1, 20),
        revenue=50_00,
        cost=55_00,
        quantity=1,
        product="Acme rocket",
        customer="acme.buyer2@example.com",
    )
    world.order(
        "globex",
        date(2026, 1, 10),
        revenue=999_00,
        cost=100_00,
        quantity=9,
        product="Globex secret plan",
        customer="globex.buyer@example.com",
    )
    return world
