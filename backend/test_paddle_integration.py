"""
backend/test_paddle_integration.py
Paddle Billing integration tests (no live Paddle API).
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import sys
import time

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///./backend/_pytest_paddle.db")
os.environ.setdefault("ADMIN_API_KEY", "test-admin-key")
os.environ.setdefault("RATE_LIMIT_ENABLED", "false")
os.environ.setdefault("PADDLE_API_KEY", "pdl_test_key")
os.environ.setdefault("PADDLE_WEBHOOK_SECRET", "pdl_test_whsec")
os.environ.setdefault("PADDLE_ENVIRONMENT", "sandbox")
os.environ.setdefault("PADDLE_PRICE_ID_INDIVIDUAL", "pri_indiv_test")
os.environ.setdefault("PADDLE_PRICE_ID_ENTERPRISE", "pri_ent_test")

for mod in ("backend.paddle_config", "backend.main", "backend.db"):
    sys.modules.pop(mod, None)

from fastapi.testclient import TestClient  # noqa: E402

from backend import db, main, paddle_config  # noqa: E402
from backend.main import app  # noqa: E402
from backend.schemas import CheckoutRequest  # noqa: E402

DB_FILE = os.path.join("backend", "_pytest_paddle.db")


def setup_module(module):  # noqa: ARG001
    if os.path.exists(DB_FILE):
        try:
            os.remove(DB_FILE)
        except OSError:
            pass


def run_async(async_fn):
    async def _wrap():
        await db.connect()
        try:
            return await async_fn()
        finally:
            await db.disconnect()

    return asyncio.run(_wrap())


def _completed_event(customer_id: str, email: str, plan_type: str):
    return {
        "event_id": f"evt_{customer_id}",
        "event_type": "transaction.completed",
        "data": {
            "id": f"txn_{customer_id}",
            "customer_id": customer_id,
            "customer": {"email": email, "name": "Test Buyer"},
            "custom_data": {"plan_type": plan_type},
            "items": [{
                "price_id": (
                    paddle_config.PADDLE_PRICE_ID_ENTERPRISE
                    if plan_type == "enterprise"
                    else paddle_config.PADDLE_PRICE_ID_INDIVIDUAL
                ),
                "quantity": 1,
            }],
        },
    }


def test_checkout_completed_creates_individual_user():
    async def body():
        res = await main.handle_paddle_event(
            _completed_event("ctm_indiv", "buyer1@example.com", "individual")
        )
        assert res["action"] == "created"
        user = await db.get_user_by_paddle_customer("ctm_indiv")
        assert user is not None
        assert user["plan_type"] == "individual"
        assert user["status"] == "active"

    run_async(body)


def test_checkout_completed_creates_enterprise_user():
    async def body():
        res = await main.handle_paddle_event(
            _completed_event("ctm_ent", "buyer2@example.com", "enterprise")
        )
        assert res["action"] == "created"
        user = await db.get_user_by_paddle_customer("ctm_ent")
        assert user["plan_type"] == "enterprise"

    run_async(body)


def test_subscription_canceled_expires_user():
    async def body():
        await main.handle_paddle_event(
            _completed_event("ctm_del", "buyer5@example.com", "individual")
        )
        res = await main.handle_paddle_event({
            "event_id": "evt_del",
            "event_type": "subscription.canceled",
            "data": {"customer_id": "ctm_del"},
        })
        assert res["action"] == "expired"
        user = await db.get_user_by_paddle_customer("ctm_del")
        assert user["status"] == "expired"

    run_async(body)


def test_duplicate_checkout_renews_same_user():
    async def body():
        await main.handle_paddle_event(
            _completed_event("ctm_dup", "dup@example.com", "individual")
        )
        res = await main.handle_paddle_event(
            _completed_event("ctm_dup", "dup@example.com", "individual")
        )
        assert res["action"] == "renewed"
        users = await db.list_users()
        matching = [u for u in users if u.get("paddle_customer_id") == "ctm_dup"]
        assert len(matching) == 1

    run_async(body)


def test_create_checkout_session_mocked(monkeypatch):
    def fake_create(**kwargs):
        assert kwargs["plan_type"] == "individual"
        return {
            "id": "txn_fake",
            "checkout": {"url": "https://sandbox-buy.paddle.com/checkout/txn_fake"},
        }

    monkeypatch.setattr(paddle_config, "create_checkout_transaction", fake_create)
    monkeypatch.setattr(paddle_config, "PADDLE_API_KEY", "pdl_test")
    monkeypatch.setattr(paddle_config, "PADDLE_PRICE_ID_INDIVIDUAL", "pri_ind")
    monkeypatch.setattr(paddle_config, "PADDLE_PRICE_ID_ENTERPRISE", "pri_ent")
    resp = main._create_paddle_checkout(
        "individual",
        CheckoutRequest(
            success_url="https://sportsanalyzer-web.vercel.app/?checkout=success",
            cancel_url="https://sportsanalyzer-web.vercel.app/?checkout=cancel",
        ),
    )
    assert "paddle.com" in resp.checkout_url


def test_webhook_signature_roundtrip():
    secret = "pdl_test_whsec"
    paddle_config.PADDLE_WEBHOOK_SECRET = secret
    body = json.dumps({"event_type": "ping", "data": {}})
    ts = str(int(time.time()))
    h1 = hmac.new(secret.encode(), f"{ts}:{body}".encode(), hashlib.sha256).hexdigest()
    assert paddle_config.verify_webhook_signature(body, f"ts={ts};h1={h1}") is True
    assert paddle_config.verify_webhook_signature(body, "ts=1;h1=deadbeef") is False


def test_legacy_stripe_webhook_is_gone():
    client = TestClient(app)
    res = client.post("/webhook/stripe")
    assert res.status_code == 410
