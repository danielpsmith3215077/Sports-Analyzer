import hashlib, hmac, os, time
os.environ.setdefault("ADMIN_API_KEY", "test-admin-key")
os.environ.setdefault("RATE_LIMIT_ENABLED", "false")
os.environ["PADDLE_WEBHOOK_SECRET"] = "test_webhook_secret_paddle"
os.environ.setdefault("PADDLE_PRICE_ID_INDIVIDUAL", "pri_individual_test")
os.environ.setdefault("PADDLE_PRICE_ID_ENTERPRISE", "pri_enterprise_test")
os.environ.setdefault("PADDLE_ENVIRONMENT", "sandbox")

import importlib
import backend.paddle_config as paddle_config
importlib.reload(paddle_config)

def _sign(body: str, secret: str = "test_webhook_secret_paddle") -> str:
    ts = int(time.time())
    digest = hmac.new(secret.encode(), f"{ts}:{body}".encode(), hashlib.sha256).hexdigest()
    return f"ts={ts};h1={digest}"

def test_verify_webhook_signature_ok():
    body = '{"event_type":"transaction.completed"}'
    assert paddle_config.verify_webhook_signature(body, _sign(body)) is True

def test_verify_webhook_signature_rejects_bad():
    assert paddle_config.verify_webhook_signature("{}", "ts=1;h1=deadbeef") is False

def test_plan_for_price_id():
    assert paddle_config.plan_for_price_id("pri_enterprise_test") == "enterprise"
    assert paddle_config.plan_for_price_id("pri_individual_test") == "individual"
