"""Account provisioning: there is no public sign-up; only a tenant admin creates users."""

import pytest

from tests.conftest import login

NEW_USER = {"email": "new.hire@acme.test", "password": "long-enough-pass", "roles": ["analyst"]}


@pytest.mark.parametrize("path", ["/register", "/signup", "/users/register"])
def test_there_is_no_public_sign_up(client, two_tenants, path):
    response = client.post(path, json=NEW_USER)
    assert response.status_code in (404, 405)
    assert two_tenants.db.one("SELECT 1 FROM users WHERE email = ?", (NEW_USER["email"],)) is None


def test_anonymous_create_user_is_refused(client, two_tenants):
    assert client.post("/users", json=NEW_USER).status_code == 401


@pytest.mark.parametrize("role", ["manager", "analyst"])
def test_non_admin_cannot_create_users(client, two_tenants, role):
    response = client.post("/users", json=NEW_USER, headers=login(client, f"{role}@acme.test"))
    assert response.status_code == 403
    assert two_tenants.db.one("SELECT 1 FROM users WHERE email = ?", (NEW_USER["email"],)) is None


def test_admin_creates_user_who_can_sign_in(client, two_tenants):
    response = client.post("/users", json=NEW_USER, headers=login(client, "admin@acme.test"))
    assert response.status_code == 201
    assert response.json() == {
        "id": response.json()["id"],
        "email": "new.hire@acme.test",
        "tenant_id": "acme",
        "roles": ["analyst"],
    }
    me = client.get("/me", headers=login(client, "new.hire@acme.test", "long-enough-pass")).json()
    assert me["tenant_id"] == "acme" and me["roles"] == ["analyst"]


def test_password_is_stored_hashed(client, two_tenants):
    client.post("/users", json=NEW_USER, headers=login(client, "admin@acme.test"))
    row = two_tenants.db.one(
        "SELECT password_hash FROM users WHERE email = ?", (NEW_USER["email"],)
    )
    assert NEW_USER["password"] not in row["password_hash"]
    assert row["password_hash"].startswith("pbkdf2_sha256$")


def test_email_is_normalised(client, two_tenants):
    body = {**NEW_USER, "email": "  New.Hire@ACME.test "}
    response = client.post("/users", json=body, headers=login(client, "admin@acme.test"))
    assert response.json()["email"] == "new.hire@acme.test"


def test_duplicate_email_conflicts_even_across_case(client, two_tenants):
    headers = login(client, "admin@acme.test")
    assert client.post("/users", json=NEW_USER, headers=headers).status_code == 201
    again = {**NEW_USER, "email": "NEW.HIRE@acme.test"}
    assert client.post("/users", json=again, headers=headers).status_code == 409


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"email": "not-an-email"}, "valid email"),
        ({"email": ""}, "valid email"),
        ({"password": "short"}, "at least 12"),
        ({"password": "x" * 11}, "at least 12"),
        ({"roles": []}, "at least one role"),
        ({"roles": ["owner"]}, "unknown roles"),
    ],
)
def test_bad_user_data_is_rejected(client, two_tenants, change, reason):
    response = client.post(
        "/users", json={**NEW_USER, **change}, headers=login(client, "admin@acme.test")
    )
    assert response.status_code == 422
    assert reason in response.text


def test_password_of_exactly_twelve_characters_is_accepted(client, two_tenants):
    response = client.post(
        "/users", json={**NEW_USER, "password": "x" * 12}, headers=login(client, "admin@acme.test")
    )
    assert response.status_code == 201


def test_missing_email_is_rejected(client, two_tenants):
    body = {k: v for k, v in NEW_USER.items() if k != "email"}
    response = client.post("/users", json=body, headers=login(client, "admin@acme.test"))
    assert response.status_code == 422


def test_admin_cannot_delete_themself(client, two_tenants):
    headers = login(client, "admin@acme.test")
    me = client.get("/me", headers=headers).json()
    assert client.delete(f"/users/{me['id']}", headers=headers).status_code == 409


def test_deleted_user_is_signed_out(client, two_tenants):
    analyst_headers = login(client, "analyst@acme.test")
    analyst_id = client.get("/me", headers=analyst_headers).json()["id"]
    response = client.delete(f"/users/{analyst_id}", headers=login(client, "admin@acme.test"))
    assert response.status_code == 204
    assert client.get("/me", headers=analyst_headers).status_code == 401
