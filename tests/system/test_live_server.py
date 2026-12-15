"""System tests: start the real server process and talk to it over HTTP, like a client would.

These catch what in-process tests cannot: the app factory, server start-up, real sockets,
headers on the wire and the seeded demo data.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from collections.abc import Iterator

import httpx
import pytest

from tenant_reports.seed import DEMO_PASSWORD


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def base_url() -> Iterator[str]:
    port = _free_port()
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "tenant_reports.seed:demo_app",
            "--factory",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        env={**os.environ, "PYTHONPATH": "src"},
    )
    url = f"http://127.0.0.1:{port}"
    try:
        deadline = time.monotonic() + 20
        while True:
            try:
                if httpx.get(f"{url}/health", timeout=1).status_code == 200:
                    break
            except httpx.TransportError:
                pass
            if proc.poll() is not None or time.monotonic() > deadline:
                pytest.fail("server did not start")
            time.sleep(0.2)
        yield url
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def sign_in(url: str, email: str) -> dict[str, str]:
    r = httpx.post(f"{url}/auth/login", json={"email": email, "password": DEMO_PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


YEAR = {"start": "2026-01-01", "end": "2026-12-31"}


def test_end_to_end_admin_flow(base_url):
    headers = sign_in(base_url, "admin@maple.test")
    preview = httpx.post(f"{base_url}/reports/preview", json=YEAR, headers=headers).json()
    assert preview["tenant_id"] == "maple"
    assert preview["row_count"] == 120

    export = httpx.post(f"{base_url}/reports/export", json=YEAR, headers=headers)
    assert export.status_code == 200
    assert export.text.count("\n") == 121  # header + every row, not just the preview
    assert "attachment;" in export.headers["content-disposition"]


def test_cross_tenant_request_is_refused_on_the_wire(base_url):
    headers = sign_in(base_url, "admin@maple.test")
    r = httpx.post(
        f"{base_url}/reports/preview", json={**YEAR, "tenant_id": "cedar"}, headers=headers
    )
    assert r.status_code == 403
    assert "Hardcover" not in r.text and "Atlas" not in r.text


def test_analyst_sees_no_sensitive_columns(base_url):
    headers = sign_in(base_url, "analyst@cedar.test")
    r = httpx.post(f"{base_url}/reports/export", json=YEAR, headers=headers)
    header_row = r.text.splitlines()[0].split(",")
    assert header_row == ["order_id", "order_date", "region", "product", "quantity", "revenue"]
    assert "@example.com" not in r.text


def test_no_public_sign_up_on_the_running_server(base_url):
    r = httpx.post(
        f"{base_url}/register", json={"email": "x@y.test", "password": "long-enough-pass"}
    )
    assert r.status_code == 404


def test_openapi_lists_no_register_route(base_url):
    paths = httpx.get(f"{base_url}/openapi.json").json()["paths"]
    assert not any("register" in p or "signup" in p for p in paths)
