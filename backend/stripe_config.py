"""
backend/stripe_config.py
DEPRECATED — Stripe self-serve checkout is retired.

Sports Analyzer now uses organization invoicing (see /organizations and
/invoices). Environment variables may still exist on Render/Vercel for
legacy reasons; this module no longer initializes the Stripe SDK or
performs live API calls.

Kept as a thin stub so older imports/tests do not explode on import.
"""

import logging
import os

logger = logging.getLogger("stripe_config")

STRIPE_SECRET_KEY = os.environ.get("STRIPE_SECRET_KEY", "")
STRIPE_WEBHOOK_SECRET = os.environ.get("STRIPE_WEBHOOK_SECRET", "")
STRIPE_INDIVIDUAL_PRICE_ID = os.environ.get("STRIPE_INDIVIDUAL_PRICE_ID", "")
STRIPE_ENTERPRISE_PRICE_ID = os.environ.get("STRIPE_ENTERPRISE_PRICE_ID", "")


def is_configured() -> bool:
    """Always False — Stripe checkout is retired."""
    return False


def price_id_for_plan(plan_type: str) -> str:
    return ""


def plan_for_price_id(price_id: str) -> str:
    return "individual"
