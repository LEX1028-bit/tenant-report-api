"""Report preview and export: field access by role, validation, and preview/export agreement."""

import csv
import io
from datetime import date, timedelta

import pytest

from tenant_reports.policy import ALL_FIELDS, SENSITIVE_FIELDS
from tenant_reports.reports import PREVIEW_LIMIT
from tests.conftest import login

JAN = {"start": "2026-01-01", "end": "2026-01-31"}


def test_preview_requires_sign_in(client, two_tenants):
    response = client.post("/reports/preview", json=JAN)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_admin_preview_has_all_fields_and_correct_totals(client, two_tenants):
    body = client.post(
        "/reports/preview", json=JAN, headers=login(client, "admin@acme.test")
    ).json()
    assert body["fields"] == list(ALL_FIELDS)
    assert body["row_count"] == 2
    # 100.00 + 50.00 revenue; margins 60.00 and -5.00
    assert body["totals"] == {
        "quantity": 3,
        "revenue": "150.00",
        "cost": "95.00",
        "margin": "55.00",
    }
    assert [r["margin"] for r in body["rows"]] == ["60.00", "-5.00"]


def test_analyst_default_view_hides_sensitive_fields(client, two_tenants):
    response = client.post("/reports/preview", json=JAN, headers=login(client, "analyst@acme.test"))
    body = response.json()
    assert not set(body["fields"]) & SENSITIVE_FIELDS
    assert all(not set(row) & SENSITIVE_FIELDS for row in body["rows"])
    assert "acme.buyer1@example.com" not in response.text
    assert set(body["totals"]) == {"quantity", "revenue"}


@pytest.mark.parametrize("endpoint", ["/reports/preview", "/reports/export"])
@pytest.mark.parametrize("field", sorted(SENSITIVE_FIELDS))
def test_analyst_asking_for_a_sensitive_field_is_refused(client, two_tenants, endpoint, field):
    response = client.post(
        endpoint,
        json={**JAN, "fields": ["product", field]},
        headers=login(client, "analyst@acme.test"),
    )
    assert response.status_code == 403
    assert response.json()["detail"]["forbidden_fields"] == [field]


def test_requested_fields_come_back_in_requested_order(client, two_tenants):
    body = client.post(
        "/reports/preview",
        json={**JAN, "fields": ["revenue", "product", "revenue"]},
        headers=login(client, "manager@acme.test"),
    ).json()
    assert body["fields"] == ["revenue", "product"]
    assert list(body["rows"][0]) == ["revenue", "product"]


@pytest.mark.parametrize(
    ("payload", "reason"),
    [
        ({"start": "2026-02-01", "end": "2026-01-01"}, "on or after"),
        ({"start": "2026-01-01", "end": "2027-01-02"}, "at most 366"),
        ({"start": "2026-01-01"}, "Field required"),
        ({"start": "2026-02-30", "end": "2026-03-01"}, "valid date"),
        ({**JAN, "fields": []}, "must not be empty"),
        ({**JAN, "fields": ["password_hash"]}, "unknown fields"),
        ({**JAN, "surprise": True}, "Extra inputs"),
    ],
)
def test_invalid_requests_are_rejected_with_a_reason(client, two_tenants, payload, reason):
    response = client.post(
        "/reports/preview", json=payload, headers=login(client, "admin@acme.test")
    )
    assert response.status_code == 422
    assert reason in response.text


def test_full_year_in_a_leap_year_is_allowed(client, two_tenants):
    response = client.post(
        "/reports/preview",
        json={"start": "2028-01-01", "end": "2028-12-31"},  # 366 days
        headers=login(client, "admin@acme.test"),
    )
    assert response.status_code == 200


def test_preview_is_capped_but_counts_everything(client, two_tenants):
    for i in range(PREVIEW_LIMIT + 7):
        two_tenants.order("acme", date(2026, 3, 1) + timedelta(days=i % 28))
    body = client.post(
        "/reports/preview",
        json={"start": "2026-03-01", "end": "2026-03-31"},
        headers=login(client, "admin@acme.test"),
    ).json()
    assert body["row_count"] == PREVIEW_LIMIT + 7
    assert len(body["rows"]) == PREVIEW_LIMIT


def test_export_csv_matches_preview(client, two_tenants):
    headers = login(client, "manager@acme.test")
    preview = client.post("/reports/preview", json=JAN, headers=headers).json()
    response = client.post("/reports/export", json=JAN, headers=headers)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert (
        'filename="report_acme_2026-01-01_2026-01-31.csv"'
        in response.headers["content-disposition"]
    )
    exported = list(csv.DictReader(io.StringIO(response.text)))
    as_text = [{k: str(v) for k, v in row.items()} for row in preview["rows"]]
    assert exported == as_text


def test_export_json_respects_role(client, two_tenants):
    response = client.post(
        "/reports/export",
        json={**JAN, "format": "json"},
        headers=login(client, "analyst@acme.test"),
    )
    body = response.json()
    assert response.headers["content-type"] == "application/json"
    assert not set(body["fields"]) & SENSITIVE_FIELDS
    assert len(body["rows"]) == 2


def test_export_neutralises_formula_in_product_names(client, world):
    world.tenant("acme")
    world.user("admin@acme.test", "acme", "admin")
    world.order("acme", date(2026, 1, 2), product='=HYPERLINK("http://evil.example")')
    response = client.post(
        "/reports/export",
        json={**JAN, "fields": ["product"]},
        headers=login(client, "admin@acme.test"),
    )
    assert list(csv.reader(io.StringIO(response.text)))[1] == [
        '\'=HYPERLINK("http://evil.example")'
    ]


def test_empty_period_gives_empty_report_not_error(client, two_tenants):
    body = client.post(
        "/reports/preview",
        json={"start": "2025-06-01", "end": "2025-06-30"},
        headers=login(client, "admin@acme.test"),
    ).json()
    assert body["row_count"] == 0
    assert body["rows"] == []
    assert body["totals"]["revenue"] == "0.00"
