"""
backend/paddle_config.py
Central Paddle Billing configuration. Secrets come from the environment.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import time
from typing import Any

import requests

logger = logging.getLogger("paddle_config")

PADDLE_API_KEY = os.environ.get("PADDLE_API_KEY", "").strip()
PADDLE_WEBHOOK_SECRET = os.environ.get("PADDLE_WEBHOOK_SECRET", "").strip()
PADDLE_ENVIRONMENT = (
    os.environ.get("PADDLE_ENVIRONMENT", "sandbox").strip().lower() or "sandbox"
)
PADDLE_PRICE_ID_INDIVIDUAL = os.environ.get("PADDLE_PRICE_ID_INDIVIDUAL", "").strip()
PADDLE_PRICE_ID_ENTERPRISE = os.environ.get("PADDLE_PRICE_ID_ENTERPRISE", "").strip()
PADDLE_CLIENT_TOKEN = os.environ.get(
    "PADDLE_CLIENT_TOKEN",
    os.environ.get("NEXT_PUBLIC_PADDLE_CLIENT_TOKEN", ""),
).strip()

_API_BASE = {
    "sandbox": "https://sandbox-api.paddle.com",
    "production": "https://api.paddle.com",
    "live": "https://api.paddle.com",
}
WEBHOOK_MAX_AGE_SECONDS = int(os.environ.get("PADDLE_WEBHOOK_MAX_AGE_SECONDS", "300"))


def api_base_url() -> str:
    return _API_BASE.get(PADDLE_ENVIRONMENT, _API_BASE["sandbox"])


def is_sandbox() -> bool:
    return PADDLE_ENVIRONMENT not in ("production", "live")


def _warn_if_missing() -> None:
    missing = [
        name
        for name, val in [
            ("PADDLE_API_KEY", PADDLE_API_KEY),
            ("PADDLE_WEBHOOK_SECRET", PADDLE_WEBHOOK_SECRET),
            ("PADDLE_PRICE_ID_INDIVIDUAL", PADDLE_PRICE_ID_INDIVIDUAL),
            ("PADDLE_PRICE_ID_ENTERPRISE", PADDLE_PRICE_ID_ENTERPRISE),
        ]
        if not val
    ]
    if missing:
        if not logging.getLogger().handlers:
            logging.basicConfig(level=logging.INFO)
        logger.error(
            "Missing Paddle environment variable(s): %s. Checkout/webhook disabled.",
            ", ".join(missing),
        )


_warn_if_missing()


def is_configured() -> bool:
    return bool(
        PADDLE_API_KEY and PADDLE_PRICE_ID_INDIVIDUAL and PADDLE_PRICE_ID_ENTERPRISE
    )


def is_webhook_configured() -> bool:
    return bool(PADDLE_WEBHOOK_SECRET)


def price_id_for_plan(plan_type: str) -> str:
    return {
        "individual": PADDLE_PRICE_ID_INDIVIDUAL,
        "enterprise": PADDLE_PRICE_ID_ENTERPRISE,
    }.get(plan_type, "")


def plan_for_price_id(price_id: str | None) -> str:
    if price_id and price_id == PADDLE_PRICE_ID_ENTERPRISE:
        return "enterprise"
    if price_id and price_id == PADDLE_PRICE_ID_INDIVIDUAL:
        return "individual"
    return "individual"


def _headers() -> dict[str, str]:
    return {
        "Authorization": f"Bearer {PADDLE_API_KEY}",
        "Content-Type": "application/json",
        "Paddle-Version": "1",
    }


def create_checkout_transaction(
    *,
    plan_type: str,
    success_url: str | None = None,
    customer_email: str | None = None,
) -> dict[str, Any]:
    price_id = price_id_for_plan(plan_type)
    if not price_id:
        raise ValueError(f"No Paddle price ID configured for plan {plan_type!r}")
    body: dict[str, Any] = {
        "items": [{"price_id": price_id, "quantity": 1}],
        "collection_mode": "automatic",
        "custom_data": {"plan_type": plan_type},
    }
    if success_url:
        body["checkout"] = {"url": success_url}
    if customer_email:
        body["customer"] = {"email": customer_email}
    resp = requests.post(
        f"{api_base_url()}/transactions",
        headers=_headers(),
        json=body,
        timeout=30,
    )
    if resp.status_code >= 400:
        raise RuntimeError(
            f"Paddle transaction create failed ({resp.status_code}): {resp.text[:500]}"
        )
    data = resp.json().get("data")
    if not isinstance(data, dict):
        raise RuntimeError("Paddle transaction create returned unexpected payload")
    return data


def fetch_customer(customer_id: str) -> dict[str, Any] | None:
    if not customer_id or not PADDLE_API_KEY:
        return None
    resp = requests.get(
        f"{api_base_url()}/customers/{customer_id}",
        headers=_headers(),
        timeout=20,
    )
    if resp.status_code >= 400:
        logger.warning("Failed to fetch Paddle customer %s: %s", customer_id, resp.status_code)
        return None
    data = resp.json().get("data")
    return data if isinstance(data, dict) else None


def verify_webhook_signature(raw_body: bytes | str, signature_header: str) -> bool:
    if not PADDLE_WEBHOOK_SECRET or not signature_header:
        return False
    ts = h1 = None
    for part in signature_header.split(";"):
        part = part.strip()
        if part.startswith("ts="):
            ts = part[3:]
        elif part.startswith("h1="):
            h1 = part[3:]
    if not ts or not h1:
        return False
    try:
        event_ts = int(ts)
    except ValueError:
        return False
    if abs(int(time.time()) - event_ts) > WEBHOOK_MAX_AGE_SECONDS:
        return False
    body_text = raw_body.decode("utf-8") if isinstance(raw_body, bytes) else raw_body
    computed = hmac.new(
        PADDLE_WEBHOOK_SECRET.encode("utf-8"),
        f"{ts}:{body_text}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(computed, h1)
