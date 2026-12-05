"""
backend/test_invoice_flow.py
Organization invoicing tests (replaces Stripe checkout integration tests).

Requires a reachable DATABASE_URL (Postgres). Skips cleanly when unset.
"""

import os
import sys

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("ADMIN_API_KEY", "test-admin-key")
os.environ.setdefault("RATE_LIMIT_ENABLED", "false")

from backend.main import app  # noqa: E402

ADMIN = {"X-Admin-Key": "test-admin-key"}


def _db_ready() -> bool:
    raw = os.environ.get("DATABASE_URL", "").strip()
    if not raw or "YOUR_PROJECT" in raw or raw.startswith("sqlite"):
        return False
    return True


pytestmark = pytest.mark.skipif(
    not _db_ready(),
    reason="DATABASE_URL Postgres required for invoice flow tests",
)


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_stripe_webhook_still_gone(client: TestClient):
    res = client.post("/webhook/stripe", json={})
    assert res.status_code == 410


def test_checkout_config_public(client: TestClient):
    res = client.get("/checkout/config")
    assert res.status_code == 200
    body = res.json()
    assert "configured" in body
    assert body["environment"] in ("sandbox", "production")


def test_checkout_requires_paddle_config(client: TestClient):
    res = client.post(
        "/checkout/individual",
        json={
            "success_url": "https://sportsanalyzer-web.vercel.app/?checkout=success",
            "cancel_url": "https://sportsanalyzer-web.vercel.app/?checkout=cancel",
        },
    )
    assert res.status_code in (200, 502, 503)


def test_org_invoice_mark_paid_creates_license(client: TestClient):
    org_res = client.post(
        "/organizations",
        headers=ADMIN,
        json={
            "name": "Acme Desk",
            "billing_email": "billing-acme-invoice-test@example.com",
            "contact_name": "Alex Acme",
        },
    )
    assert org_res.status_code == 201, org_res.text
    org = org_res.json()

    inv_res = client.post(
        "/invoices",
        headers=ADMIN,
        json={
            "org_id": org["id"],
            "amount_cents": 250_000,
            "currency": "USD",
            "description": "Enterprise license",
        },
    )
    assert inv_res.status_code == 201, inv_res.text
    invoice = inv_res.json()
    assert invoice["status"] == "draft"
    assert invoice["invoice_number"].startswith("INV-")

    sent = client.post(f"/invoices/{invoice['id']}/send", headers=ADMIN)
    assert sent.status_code == 200
    assert sent.json()["status"] == "sent"
    assert sent.json()["sent_at"] is not None

    paid = client.post(f"/invoices/{invoice['id']}/mark-paid", headers=ADMIN)
    assert paid.status_code == 200, paid.text
    body = paid.json()
    assert body["invoice"]["status"] == "paid"
    assert body["access_token"]
    assert body["license_user"]["plan_type"] == "enterprise"
    assert body["license_user"]["organization_id"] == org["id"]

    validate = client.get(f"/validate/{body['access_token']}")
    assert validate.status_code == 200
    assert validate.json()["valid"] is True


def test_public_invoice_request(client: TestClient):
    res = client.post(
        "/invoice-requests",
        json={
            "org_name": "Beta Analytics",
            "billing_email": "ops-beta-invoice-test@example.com",
            "contact_name": "Sam Beta",
            "message": "Need 5 seats",
        },
    )
    assert res.status_code == 201, res.text
    assert res.json()["status"] == "new"

    listed = client.get("/invoice-requests", headers=ADMIN)
    assert listed.status_code == 200
    emails = {r["billing_email"] for r in listed.json()}
    assert "ops-beta-invoice-test@example.com" in emails


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
