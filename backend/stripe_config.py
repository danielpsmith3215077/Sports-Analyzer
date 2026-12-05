"""DEPRECATED — Stripe retired. Use backend.paddle_config."""
import logging
logger = logging.getLogger("stripe_config")
STRIPE_SECRET_KEY = ""
STRIPE_WEBHOOK_SECRET = ""
STRIPE_INDIVIDUAL_PRICE_ID = ""
STRIPE_ENTERPRISE_PRICE_ID = ""

def is_configured() -> bool:
    return False

def price_id_for_plan(plan_type: str) -> str:  # noqa: ARG001
    return ""

def plan_for_price_id(price_id: str) -> str:  # noqa: ARG001
    return "individual"
