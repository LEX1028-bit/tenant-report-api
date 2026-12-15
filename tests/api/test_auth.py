"""Sign-in, sessions, lockout and password reset."""

import pytest

from tests.conftest import PASSWORD, login

GENERIC_LOGIN = "invalid email or password"
NEW_PASSWORD = "brand-new-password-1"


def reset_code(mailer, email):
    messages = [m for m in mailer.outbox if m.to == email]
    assert messages, f"no reset mail for {email}"
    return messages[-1].body.rsplit(" ", 1)[-1]


# ----------------------------------------------------------------- sign-in
def test_login_returns_a_working_token(client, two_tenants):
    me = client.get("/me", headers=login(client, "analyst@acme.test")).json()
    assert me["email"] == "analyst@acme.test"
    assert "cost" not in me["visible_fields"]


def test_wrong_password_and_unknown_email_look_the_same(client, two_tenants):
    wrong = client.post("/auth/login", json={"email": "admin@acme.test", "password": "nope"})
    unknown = client.post("/auth/login", json={"email": "ghost@acme.test", "password": "nope"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json() == {"detail": GENERIC_LOGIN}


def test_login_email_is_case_insensitive(client, two_tenants):
    response = client.post("/auth/login", json={"email": " Admin@ACME.test ", "password": PASSWORD})
    assert response.status_code == 200


@pytest.mark.parametrize(
    "header", [None, "", "Bearer", "Bearer ", "Basic abc", "Bearer not-a-real-token"]
)
def test_bad_authorization_headers_get_401(client, two_tenants, header):
    headers = {} if header is None else {"Authorization": header}
    assert client.get("/me", headers=headers).status_code == 401


def test_session_expires_after_eight_hours(client, two_tenants, clock):
    headers = login(client, "admin@acme.test")
    clock.advance(hours=7, minutes=59)
    assert client.get("/me", headers=headers).status_code == 200
    clock.advance(minutes=1)
    assert client.get("/me", headers=headers).status_code == 401


def test_logout_ends_only_that_session(client, two_tenants):
    laptop = login(client, "admin@acme.test")
    phone = login(client, "admin@acme.test")
    assert client.post("/auth/logout", headers=laptop).status_code == 204
    assert client.get("/me", headers=laptop).status_code == 401
    assert client.get("/me", headers=phone).status_code == 200


# ----------------------------------------------------------------- lockout
def fail(client, email, times):
    for _ in range(times):
        client.post("/auth/login", json={"email": email, "password": "wrong-password"})


def test_fifth_failure_locks_even_the_right_password(client, two_tenants):
    fail(client, "admin@acme.test", 5)
    response = client.post("/auth/login", json={"email": "admin@acme.test", "password": PASSWORD})
    assert response.status_code == 429


def test_four_failures_do_not_lock(client, two_tenants):
    fail(client, "admin@acme.test", 4)
    login(client, "admin@acme.test")


def test_lock_lifts_after_fifteen_minutes(client, two_tenants, clock):
    fail(client, "admin@acme.test", 5)
    clock.advance(minutes=15, seconds=1)
    login(client, "admin@acme.test")


def test_success_resets_the_failure_count(client, two_tenants):
    fail(client, "admin@acme.test", 4)
    login(client, "admin@acme.test")
    fail(client, "admin@acme.test", 4)
    login(client, "admin@acme.test")


def test_lockout_is_per_account(client, two_tenants):
    fail(client, "admin@acme.test", 5)
    login(client, "manager@acme.test")


# ---------------------------------------------------------- password reset
def test_forgot_password_gives_the_same_reply_either_way(client, two_tenants, mailer):
    known = client.post("/auth/password/forgot", json={"email": "admin@acme.test"})
    unknown = client.post("/auth/password/forgot", json={"email": "ghost@acme.test"})
    assert known.status_code == unknown.status_code == 202
    assert known.json() == unknown.json()
    assert [m.to for m in mailer.outbox] == ["admin@acme.test"]


def test_full_reset_flow(client, two_tenants, mailer):
    old_session = login(client, "admin@acme.test")
    client.post("/auth/password/forgot", json={"email": "admin@acme.test"})
    code = reset_code(mailer, "admin@acme.test")

    response = client.post(
        "/auth/password/reset", json={"token": code, "new_password": NEW_PASSWORD}
    )
    assert response.status_code == 204
    assert client.get("/me", headers=old_session).status_code == 401  # signed out everywhere
    assert (
        client.post(
            "/auth/login", json={"email": "admin@acme.test", "password": PASSWORD}
        ).status_code
        == 401
    )
    login(client, "admin@acme.test", NEW_PASSWORD)


def test_reset_code_works_only_once(client, two_tenants, mailer):
    client.post("/auth/password/forgot", json={"email": "admin@acme.test"})
    code = reset_code(mailer, "admin@acme.test")
    body = {"token": code, "new_password": NEW_PASSWORD}
    assert client.post("/auth/password/reset", json=body).status_code == 204
    again = client.post("/auth/password/reset", json={**body, "new_password": "attacker-pass-99"})
    assert again.status_code == 400
    login(client, "admin@acme.test", NEW_PASSWORD)


def test_reset_code_expires_after_thirty_minutes(client, two_tenants, mailer, clock):
    client.post("/auth/password/forgot", json={"email": "admin@acme.test"})
    code = reset_code(mailer, "admin@acme.test")
    clock.advance(minutes=30)
    response = client.post(
        "/auth/password/reset", json={"token": code, "new_password": NEW_PASSWORD}
    )
    assert response.status_code == 400
    login(client, "admin@acme.test")  # old password still works


def test_new_request_cancels_the_older_code(client, two_tenants, mailer):
    client.post("/auth/password/forgot", json={"email": "admin@acme.test"})
    first = reset_code(mailer, "admin@acme.test")
    client.post("/auth/password/forgot", json={"email": "admin@acme.test"})
    second = reset_code(mailer, "admin@acme.test")
    assert first != second
    stale = client.post("/auth/password/reset", json={"token": first, "new_password": NEW_PASSWORD})
    assert stale.status_code == 400
    fresh = client.post(
        "/auth/password/reset", json={"token": second, "new_password": NEW_PASSWORD}
    )
    assert fresh.status_code == 204


def test_weak_new_password_leaves_everything_unchanged(client, two_tenants, mailer):
    session = login(client, "admin@acme.test")
    client.post("/auth/password/forgot", json={"email": "admin@acme.test"})
    code = reset_code(mailer, "admin@acme.test")

    weak = client.post("/auth/password/reset", json={"token": code, "new_password": "short"})
    assert weak.status_code == 422
    # The failed attempt must not burn the code, change the password or sign anyone out.
    assert client.get("/me", headers=session).status_code == 200
    login(client, "admin@acme.test")
    ok = client.post("/auth/password/reset", json={"token": code, "new_password": NEW_PASSWORD})
    assert ok.status_code == 204


def test_made_up_code_is_rejected(client, two_tenants):
    response = client.post(
        "/auth/password/reset", json={"token": "guess", "new_password": NEW_PASSWORD}
    )
    assert response.status_code == 400
    assert response.json() == {"detail": "reset link is invalid or has expired"}


def test_reset_only_touches_that_users_sessions(client, two_tenants, mailer):
    other = login(client, "manager@acme.test")
    client.post("/auth/password/forgot", json={"email": "admin@acme.test"})
    code = reset_code(mailer, "admin@acme.test")
    client.post("/auth/password/reset", json={"token": code, "new_password": NEW_PASSWORD})
    assert client.get("/me", headers=other).status_code == 200


def test_health_needs_no_sign_in(client):
    assert client.get("/health").json() == {"status": "ok"}
