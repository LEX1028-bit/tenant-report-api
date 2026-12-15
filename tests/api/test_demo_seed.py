"""The seeded demo data is part of the product (README quick start), so it is tested too."""

import pytest
from fastapi.testclient import TestClient

from tenant_reports.app import create_app
from tenant_reports.db import Database
from tenant_reports.seed import DEMO_PASSWORD, DEMO_USERS, seed
from tests.conftest import FAST_ITERATIONS, login


@pytest.fixture
def make_client():
    opened: list[Database] = []

    def factory() -> tuple[TestClient, Database]:
        db = Database()
        opened.append(db)
        seed(db, iterations=FAST_ITERATIONS, orders=30)
        return TestClient(create_app(db=db, password_iterations=FAST_ITERATIONS)), db

    yield factory
    for db in opened:
        db.close()


def test_every_demo_user_can_sign_in_to_their_tenant(make_client):
    client, _ = make_client()
    for email, tenant, role in DEMO_USERS:
        me = client.get("/me", headers=login(client, email, DEMO_PASSWORD)).json()
        assert (me["tenant_id"], me["roles"]) == (tenant, [role])


def test_seed_is_deterministic_and_has_no_real_addresses(make_client):
    _, a = make_client()
    _, b = make_client()
    query = "SELECT tenant_id, order_date, product, revenue_cents FROM orders ORDER BY id"
    assert [tuple(r) for r in a.all(query)] == [tuple(r) for r in b.all(query)]
    emails = {r["customer_email"] for r in a.all("SELECT customer_email FROM orders")}
    assert all(e.endswith("@example.com") for e in emails)


def test_seed_includes_loss_making_orders(make_client):
    _, db = make_client()
    assert db.one("SELECT COUNT(*) AS n FROM orders WHERE cost_cents > revenue_cents")["n"] > 0
