"""Tenant isolation: the main risk in a shared multi-company service.

Each test signs in as Acme and tries to reach Globex data in a different way. A 200 on its own
is never enough: the tests also check that the body holds no Globex data.
"""

import pytest

from tests.conftest import login

JAN = {"start": "2026-01-01", "end": "2026-01-31"}
GLOBEX_MARKERS = ("Globex secret plan", "globex.buyer@example.com", "999.00")


def assert_no_globex_data(text: str) -> None:
    for marker in GLOBEX_MARKERS:
        assert marker not in text


@pytest.mark.parametrize("role", ["admin", "manager", "analyst"])
@pytest.mark.parametrize("endpoint", ["/reports/preview", "/reports/export"])
def test_naming_another_tenant_is_forbidden(client, two_tenants, role, endpoint):
    headers = login(client, f"{role}@acme.test")
    response = client.post(endpoint, json={**JAN, "tenant_id": "globex"}, headers=headers)
    assert response.status_code == 403
    assert response.json()["detail"] == "cross-tenant access denied"
    assert_no_globex_data(response.text)


@pytest.mark.parametrize("endpoint", ["/reports/preview", "/reports/export"])
def test_own_tenant_by_name_still_works(client, two_tenants, endpoint):
    headers = login(client, "admin@acme.test")
    response = client.post(endpoint, json={**JAN, "tenant_id": "acme"}, headers=headers)
    assert response.status_code == 200
    assert "Acme anvil" in response.text
    assert_no_globex_data(response.text)


def test_default_scope_is_the_session_tenant(client, two_tenants):
    headers = login(client, "admin@globex.test")
    body = client.post("/reports/preview", json=JAN, headers=headers).json()
    assert body["tenant_id"] == "globex"
    assert [r["product"] for r in body["rows"]] == ["Globex secret plan"]


def test_unknown_tenant_is_also_forbidden(client, two_tenants):
    headers = login(client, "admin@acme.test")
    response = client.post(
        "/reports/preview", json={**JAN, "tenant_id": "does-not-exist"}, headers=headers
    )
    assert response.status_code == 403


def test_admin_cannot_create_user_in_another_tenant(client, two_tenants):
    headers = login(client, "admin@acme.test")
    response = client.post(
        "/users",
        json={
            "email": "spy@globex.test",
            "password": "long-enough-pass",
            "roles": ["admin"],
            "tenant_id": "globex",
        },
        headers=headers,
    )
    assert response.status_code == 403
    assert two_tenants.db.one("SELECT 1 FROM users WHERE email = 'spy@globex.test'") is None


def test_user_list_shows_own_tenant_only(client, two_tenants):
    headers = login(client, "admin@acme.test")
    emails = {u["email"] for u in client.get("/users", headers=headers).json()}
    assert emails == {"admin@acme.test", "manager@acme.test", "analyst@acme.test"}


def test_deleting_another_tenants_user_looks_like_not_found(client, two_tenants):
    globex_user = two_tenants.db.one("SELECT id FROM users WHERE email = 'analyst@globex.test'")
    headers = login(client, "admin@acme.test")
    response = client.delete(f"/users/{globex_user['id']}", headers=headers)
    # 404, not 403: the response must not confirm that the id exists elsewhere.
    assert response.status_code == 404
    assert two_tenants.db.one("SELECT 1 FROM users WHERE id = ?", (globex_user["id"],))
