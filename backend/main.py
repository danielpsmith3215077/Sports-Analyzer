"""
backend/main.py
Cloud-ready FastAPI service for the Sports Analyzer platform.

Async, Supabase/PostgreSQL-backed (via the `databases` library) account +
licensing core, plus Paddle Billing checkout/webhooks for self-serve access.

Optional organization invoice admin APIs remain for manual B2B ops; marketing
checkout uses Paddle. Legacy Stripe routes return 410 Gone.

Run locally:
    uvicorn backend.main:app --reload --port 8000

Set DATABASE_URL to your Supabase Postgres connection string in production;
ensure_schema() applies tables on startup.
"""

import json
import logging
import os
import re
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware

from backend import db, paddle_config
from backend.admin_auth import require_admin_key
from backend.security_middleware import (
    RequestGuardMiddleware,
    SecurityHeadersMiddleware,
    sanitize_text,
)
from backend.schemas import (
    AdminStats,
    AdminVerifyResponse,
    CheckoutConfigResponse,
    CheckoutRequest,
    CheckoutResponse,
    EnterpriseInvite,
    GoneResponse,
    InvoiceCreate,
    InvoiceOut,
    InvoicePaidResponse,
    InvoiceRequestCreate,
    InvoiceRequestOut,
    InvoiceRequestStatusUpdate,
    OrganizationCreate,
    OrganizationOut,
    OrganizationUpdate,
    UserCreate,
    UserOut,
    ValidateResponse,
)


logger = logging.getLogger("sports_analyzer.api")

_STRIPE_GONE = (
    "Stripe is retired. Use Paddle checkout (POST /checkout/individual|enterprise) "
    "or Paddle.js on the marketing site. Webhooks: POST /webhook/paddle."
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Connect to Supabase Postgres, but do NOT crash the whole service if the
    # database is briefly unreachable — the /api/healthcheck keep-alive must
    # keep responding so Render's free tier does not spin the container down.
    try:
        await db.connect()
    except Exception as exc:  # noqa: BLE001
        logger.error("Startup DB connect failed (API will still serve health): %s", exc)
    try:
        yield
    finally:
        try:
            await db.disconnect()
        except Exception:  # noqa: BLE001
            pass


app = FastAPI(
    title="Sports Analyzer — Cloud Core API",
    description="Supabase-backed accounts, licensing, and Paddle Billing.",
    version="2.2.0",
    lifespan=lifespan,
    # Hide OpenAPI docs in production — reduces attack surface (schema enumeration).
    docs_url="/docs" if os.environ.get("ENABLE_API_DOCS", "").lower() in ("1", "true") else None,
    redoc_url=None,
)

# ---------------------------------------------------------------------------
# Security middleware (Zero Trust — verify every request before handler logic)
# Order: outermost first. CORS wraps security headers; guards run inside CORS.
# ---------------------------------------------------------------------------
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RequestGuardMiddleware)

# ---------------------------------------------------------------------------
# CORS: least-privilege origin allowlist for known Sports Analyzer surfaces.
# Threat mitigated: cross-origin data exfiltration from admin endpoints.
# Preview deploys: sportsanalyzer-web-* and sportsanalyzer-*-pr-*.vercel.app
# ---------------------------------------------------------------------------
_LOCAL_ORIGINS = [
    f"http://{host}:{port}"
    for host in ("localhost", "127.0.0.1")
    for port in (3000, 8000, 8501, 8502, 8503)
]

_PRODUCTION_ORIGINS = [
    "https://sportsanalyzer-web.vercel.app",
    "https://sportsanalyzer-dashboard.onrender.com",
    "https://sportsanalyzer-admin.onrender.com",
]

# Project-scoped regex — no longer allows arbitrary *.vercel.app / *.onrender.com
_CORS_ORIGIN_REGEX = (
    r"^https://sportsanalyzer(-web)?(-[a-z0-9-]+)?\.vercel\.app$"
    r"|^https://sportsanalyzer-(dashboard|admin|api)(-[a-z0-9-]+)?\.onrender\.com$"
)

_extra_origins = [
    o.strip()
    for o in os.environ.get("CORS_EXTRA_ORIGINS", "").split(",")
    if o.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_LOCAL_ORIGINS + _PRODUCTION_ORIGINS + _extra_origins,
    allow_origin_regex=_CORS_ORIGIN_REGEX,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=["Content-Type", "X-Admin-Key", "Authorization", "Paddle-Signature"],
    expose_headers=["Retry-After"],
    max_age=600,
)


# ---------------------------------------------------------------------------
# Serialization
# ---------------------------------------------------------------------------
def serialize_user(row: dict) -> UserOut:
    parent = row.get("parent_enterprise_id")
    org_id = row.get("organization_id")
    return UserOut(
        id=str(row["id"]),
        email=row["email"],
        name=row.get("name"),
        plan_type=row["plan_type"],
        access_token=row["access_token"],
        paddle_customer_id=row.get("paddle_customer_id"),
        stripe_customer_id=row.get("stripe_customer_id"),
        parent_enterprise_id=str(parent) if parent is not None else None,
        organization_id=str(org_id) if org_id is not None else None,
        created_at=db.parse_dt(row["created_at"]),
        expires_at=db.parse_dt(row["expires_at"]),
        status=row["status"],
        days_remaining=db.days_remaining(row["expires_at"]),
    )


def serialize_organization(row: dict) -> OrganizationOut:
    return OrganizationOut(
        id=str(row["id"]),
        name=row["name"],
        billing_email=row["billing_email"],
        contact_name=row.get("contact_name"),
        status=row["status"],
        created_at=db.parse_dt(row["created_at"]),
    )


def _parse_line_items(raw) -> list | None:
    if raw is None:
        return None
    if isinstance(raw, (list, dict)):
        return raw if isinstance(raw, list) else [raw]
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return None
        return parsed if isinstance(parsed, list) else [parsed]
    return None


def serialize_invoice(row: dict) -> InvoiceOut:
    due = row.get("due_at")
    sent = row.get("sent_at")
    paid = row.get("paid_at")
    license_user_id = row.get("license_user_id")
    return InvoiceOut(
        id=str(row["id"]),
        org_id=str(row["org_id"]),
        invoice_number=row["invoice_number"],
        amount_cents=int(row["amount_cents"]),
        currency=row.get("currency") or "USD",
        description=row.get("description"),
        line_items=_parse_line_items(row.get("line_items")),
        status=row["status"],
        due_at=db.parse_dt(due) if due else None,
        sent_at=db.parse_dt(sent) if sent else None,
        paid_at=db.parse_dt(paid) if paid else None,
        license_user_id=str(license_user_id) if license_user_id else None,
        created_at=db.parse_dt(row["created_at"]),
    )


def serialize_invoice_request(row: dict) -> InvoiceRequestOut:
    return InvoiceRequestOut(
        id=str(row["id"]),
        org_name=row["org_name"],
        contact_name=row.get("contact_name"),
        billing_email=row["billing_email"],
        message=row.get("message"),
        status=row["status"],
        created_at=db.parse_dt(row["created_at"]),
    )


async def _get_user_or_404(user_id: str) -> dict:
    row = await db.get_user(user_id)
    if row is None:
        raise HTTPException(status_code=404, detail="User not found")
    return row


async def _get_org_or_404(org_id: str) -> dict:
    row = await db.get_organization(org_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Organization not found")
    return row


async def _get_invoice_or_404(invoice_id: str) -> dict:
    row = await db.get_invoice(invoice_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Invoice not found")
    return row


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------
@app.get("/")
async def root():
    return {"service": "Sports Analyzer — Cloud Core API", "status": "ok"}


@app.get("/api/healthcheck")
async def healthcheck():
    """Lightweight keep-alive endpoint (zero database overhead). Pinged by
    cron-job.org to keep the Render free-tier container from sleeping."""
    return {"status": "healthy"}


# ---------------------------------------------------------------------------
# Admin auth + summary (X-Admin-Key header)
# ---------------------------------------------------------------------------
_RENEWAL_WINDOW_DAYS = 7


def _compute_admin_stats(rows: list[dict]) -> AdminStats:
    active = [r for r in rows if r.get("status") == db.STATUS_ACTIVE]
    paused = [r for r in rows if r.get("status") == db.STATUS_PAUSED]
    revoked = [r for r in rows if r.get("status") == db.STATUS_REVOKED]
    pending = [
        r
        for r in active
        if 0 <= db.days_remaining(r["expires_at"]) <= _RENEWAL_WINDOW_DAYS
    ]
    active_individual = sum(1 for r in active if r.get("plan_type") == db.PLAN_INDIVIDUAL)
    active_enterprise = sum(1 for r in active if r.get("plan_type") == db.PLAN_ENTERPRISE)
    return AdminStats(
        total_users=len(rows),
        total_active=len(active),
        pending_renewals=len(pending),
        paused=len(paused),
        revoked=len(revoked),
        active_individual=active_individual,
        active_enterprise=active_enterprise,
    )


@app.post("/admin/verify", response_model=AdminVerifyResponse)
async def admin_verify(_: None = Depends(require_admin_key)):
    """Lightweight login check for admin UIs (no side effects)."""
    return AdminVerifyResponse()


@app.get("/admin/stats", response_model=AdminStats)
async def admin_stats(_: None = Depends(require_admin_key)):
    rows = await db.list_users()
    return _compute_admin_stats(rows)


# ---------------------------------------------------------------------------
# User + license endpoints (admin-protected)
# ---------------------------------------------------------------------------
# URL-safe tokens from secrets.token_urlsafe(32) — ~43 chars, [A-Za-z0-9_-]
_ACCESS_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{20,128}$")


@app.post("/users", response_model=UserOut, status_code=201)
async def create_user(payload: UserCreate, _: None = Depends(require_admin_key)):
    email = str(payload.email).strip().lower()
    name = sanitize_text(payload.name, max_length=200) or payload.name
    existing = await db.get_user_by_email(email)
    if existing:
        raise HTTPException(status_code=409, detail="A user with this email already exists")
    row = await db.create_user(
        email=email, name=name, plan_type=payload.plan_type
    )
    return serialize_user(row)


@app.get("/users", response_model=list[UserOut])
async def list_users(_: None = Depends(require_admin_key)):
    rows = await db.list_users()
    return [serialize_user(r) for r in rows]


@app.get("/users/{user_id}", response_model=UserOut)
async def get_user(user_id: str, _: None = Depends(require_admin_key)):
    return serialize_user(await _get_user_or_404(user_id))


@app.post("/users/{user_id}/pause", response_model=UserOut)
async def pause_user(user_id: str, _: None = Depends(require_admin_key)):
    row = await _get_user_or_404(user_id)
    if row["status"] == db.STATUS_REVOKED:
        raise HTTPException(status_code=409, detail="Cannot pause a revoked account")
    updated = await db.update_status(user_id, db.STATUS_PAUSED)
    return serialize_user(updated)


@app.post("/users/{user_id}/resume", response_model=UserOut)
async def resume_user(user_id: str, _: None = Depends(require_admin_key)):
    row = await _get_user_or_404(user_id)
    if row["status"] == db.STATUS_REVOKED:
        raise HTTPException(status_code=409, detail="Cannot resume a revoked account")
    if db.parse_dt(row["expires_at"]) <= db.now_utc():
        raise HTTPException(status_code=409, detail="Cannot resume an expired account")
    updated = await db.update_status(user_id, db.STATUS_ACTIVE)
    return serialize_user(updated)


@app.post("/users/{user_id}/revoke", response_model=UserOut)
async def revoke_user(user_id: str, _: None = Depends(require_admin_key)):
    await _get_user_or_404(user_id)
    updated = await db.update_status(user_id, db.STATUS_REVOKED)
    return serialize_user(updated)


@app.get("/validate/{access_token}", response_model=ValidateResponse)
async def validate_token(access_token: str):
    # Reject malformed tokens early — mitigates token-enumeration probes.
    if not _ACCESS_TOKEN_RE.match(access_token):
        return ValidateResponse(
            valid=False, days_remaining=0, plan_type="", status="not_found"
        )
    row = await db.get_user_by_token(access_token)
    if row is None:
        return ValidateResponse(
            valid=False, days_remaining=0, plan_type="", status="not_found"
        )

    # Auto-flip a lapsed-but-still-"active" record to expired so status is honest.
    if row["status"] == db.STATUS_ACTIVE and db.parse_dt(row["expires_at"]) <= db.now_utc():
        row = await db.update_status(row["id"], db.STATUS_EXPIRED)

    return ValidateResponse(
        valid=db.is_valid_row(row),
        days_remaining=db.days_remaining(row["expires_at"]),
        plan_type=row["plan_type"],
        status=row["status"],
    )


@app.post("/enterprise/{enterprise_user_id}/invite", response_model=UserOut, status_code=201)
async def enterprise_invite(
    enterprise_user_id: str,
    payload: EnterpriseInvite,
    _: None = Depends(require_admin_key),
):
    parent = await _get_user_or_404(enterprise_user_id)
    if parent["plan_type"] != db.PLAN_ENTERPRISE:
        raise HTTPException(
            status_code=400, detail="Parent account is not on an enterprise plan"
        )
    if not db.is_valid_row(parent):
        raise HTTPException(
            status_code=400, detail="Parent enterprise account is not active"
        )
    invite_email = str(payload.email).strip().lower()
    invite_name = sanitize_text(payload.name, max_length=200) or payload.name
    if await db.get_user_by_email(invite_email):
        raise HTTPException(status_code=409, detail="A user with this email already exists")

    invited = await db.create_user(
        email=invite_email,
        name=invite_name,
        plan_type=db.PLAN_ENTERPRISE,
        # Mirror the parent's exact expiration matrix (not a fresh 6 months).
        expires_at=db.parse_dt(parent["expires_at"]),
        parent_enterprise_id=str(parent["id"]),
        organization_id=parent.get("organization_id"),
    )
    return serialize_user(invited)


# ---------------------------------------------------------------------------
# Organizations (admin)
# ---------------------------------------------------------------------------
@app.post("/organizations", response_model=OrganizationOut, status_code=201)
async def create_organization(
    payload: OrganizationCreate,
    _: None = Depends(require_admin_key),
):
    name = sanitize_text(payload.name, max_length=200) or payload.name
    contact = sanitize_text(payload.contact_name, max_length=200)
    email = str(payload.billing_email).strip().lower()
    row = await db.create_organization(
        name=name,
        billing_email=email,
        contact_name=contact,
    )
    return serialize_organization(row)


@app.get("/organizations", response_model=list[OrganizationOut])
async def list_organizations(_: None = Depends(require_admin_key)):
    rows = await db.list_organizations()
    return [serialize_organization(r) for r in rows]


@app.get("/organizations/{org_id}", response_model=OrganizationOut)
async def get_organization(org_id: str, _: None = Depends(require_admin_key)):
    return serialize_organization(await _get_org_or_404(org_id))


@app.patch("/organizations/{org_id}", response_model=OrganizationOut)
async def update_organization(
    org_id: str,
    payload: OrganizationUpdate,
    _: None = Depends(require_admin_key),
):
    await _get_org_or_404(org_id)
    updated = await db.update_organization(
        org_id,
        name=sanitize_text(payload.name, max_length=200) if payload.name else None,
        billing_email=(
            str(payload.billing_email).strip().lower() if payload.billing_email else None
        ),
        contact_name=(
            sanitize_text(payload.contact_name, max_length=200)
            if payload.contact_name is not None
            else None
        ),
        status=payload.status,
    )
    return serialize_organization(updated)


# ---------------------------------------------------------------------------
# Invoices (admin)
# ---------------------------------------------------------------------------
@app.post("/invoices", response_model=InvoiceOut, status_code=201)
async def create_invoice(
    payload: InvoiceCreate,
    _: None = Depends(require_admin_key),
):
    await _get_org_or_404(payload.org_id)
    description = sanitize_text(payload.description, max_length=2000)
    line_items_json = None
    if payload.line_items:
        line_items_json = json.dumps(
            [item.model_dump() for item in payload.line_items]
        )
    row = await db.create_invoice(
        org_id=payload.org_id,
        amount_cents=payload.amount_cents,
        currency=payload.currency,
        description=description,
        due_at=payload.due_at,
        line_items=line_items_json,
    )
    return serialize_invoice(row)


@app.get("/invoices", response_model=list[InvoiceOut])
async def list_invoices(
    org_id: str | None = Query(default=None),
    _: None = Depends(require_admin_key),
):
    rows = await db.list_invoices(org_id=org_id)
    return [serialize_invoice(r) for r in rows]


@app.get("/invoices/{invoice_id}", response_model=InvoiceOut)
async def get_invoice(invoice_id: str, _: None = Depends(require_admin_key)):
    return serialize_invoice(await _get_invoice_or_404(invoice_id))


@app.post("/invoices/{invoice_id}/send", response_model=InvoiceOut)
async def send_invoice(invoice_id: str, _: None = Depends(require_admin_key)):
    invoice = await _get_invoice_or_404(invoice_id)
    if invoice["status"] == db.INVOICE_STATUS_VOID:
        raise HTTPException(status_code=409, detail="Cannot send a void invoice")
    if invoice["status"] == db.INVOICE_STATUS_PAID:
        raise HTTPException(status_code=409, detail="Invoice is already paid")
    updated = await db.mark_invoice_sent(invoice_id)
    # Recording sent_at is the system of record; email delivery is owner-operated.
    logger.info(
        "Invoice %s marked sent for org %s",
        updated["invoice_number"],
        updated["org_id"],
    )
    return serialize_invoice(updated)


@app.post("/invoices/{invoice_id}/mark-paid", response_model=InvoicePaidResponse)
async def mark_invoice_paid(invoice_id: str, _: None = Depends(require_admin_key)):
    invoice = await _get_invoice_or_404(invoice_id)
    if invoice["status"] == db.INVOICE_STATUS_VOID:
        raise HTTPException(status_code=409, detail="Cannot mark a void invoice as paid")
    if invoice["status"] == db.INVOICE_STATUS_PAID and invoice.get("license_user_id"):
        user = await _get_user_or_404(str(invoice["license_user_id"]))
        return InvoicePaidResponse(
            invoice=serialize_invoice(invoice),
            access_token=user["access_token"],
            license_user=serialize_user(user),
            dashboard_hint=f"/?token={user['access_token']}",
        )

    org = await _get_org_or_404(str(invoice["org_id"]))
    billing_email = str(org["billing_email"]).strip().lower()
    contact_name = org.get("contact_name") or org["name"]

    existing = await db.get_user_by_email(billing_email)
    if existing:
        user = await db.attach_user_to_organization(
            existing["id"],
            str(org["id"]),
            status=db.STATUS_ACTIVE,
            plan_type=db.PLAN_ENTERPRISE,
            expires_at=db.default_expiry(),
        )
    else:
        user = await db.create_user(
            email=billing_email,
            name=contact_name,
            plan_type=db.PLAN_ENTERPRISE,
            organization_id=str(org["id"]),
            status=db.STATUS_ACTIVE,
        )

    updated = await db.mark_invoice_paid(invoice_id, license_user_id=str(user["id"]))
    return InvoicePaidResponse(
        invoice=serialize_invoice(updated),
        access_token=user["access_token"],
        license_user=serialize_user(user),
        dashboard_hint=f"/?token={user['access_token']}",
    )


@app.post("/invoices/{invoice_id}/void", response_model=InvoiceOut)
async def void_invoice(invoice_id: str, _: None = Depends(require_admin_key)):
    invoice = await _get_invoice_or_404(invoice_id)
    if invoice["status"] == db.INVOICE_STATUS_PAID:
        raise HTTPException(status_code=409, detail="Cannot void a paid invoice")
    updated = await db.void_invoice(invoice_id)
    return serialize_invoice(updated)


# ---------------------------------------------------------------------------
# Invoice requests (public create + admin list/update)
# ---------------------------------------------------------------------------
@app.post("/invoice-requests", response_model=InvoiceRequestOut, status_code=201)
async def create_invoice_request(payload: InvoiceRequestCreate):
    org_name = sanitize_text(payload.org_name, max_length=200) or payload.org_name
    contact = sanitize_text(payload.contact_name, max_length=200)
    message = sanitize_text(payload.message, max_length=4000)
    email = str(payload.billing_email).strip().lower()
    row = await db.create_invoice_request(
        org_name=org_name,
        billing_email=email,
        contact_name=contact,
        message=message,
    )
    return serialize_invoice_request(row)


@app.get("/invoice-requests", response_model=list[InvoiceRequestOut])
async def list_invoice_requests(_: None = Depends(require_admin_key)):
    rows = await db.list_invoice_requests()
    return [serialize_invoice_request(r) for r in rows]


@app.patch("/invoice-requests/{request_id}", response_model=InvoiceRequestOut)
async def update_invoice_request(
    request_id: str,
    payload: InvoiceRequestStatusUpdate,
    _: None = Depends(require_admin_key),
):
    existing = await db.get_invoice_request(request_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Invoice request not found")
    updated = await db.update_invoice_request_status(request_id, payload.status)
    return serialize_invoice_request(updated)


# ---------------------------------------------------------------------------
# Paddle Billing checkout + webhooks
# ---------------------------------------------------------------------------


def _extract_price_id_from_transaction(data: dict) -> str | None:
    items = data.get("items") or []
    if not isinstance(items, list):
        return None
    for item in items:
        if not isinstance(item, dict):
            continue
        price = item.get("price")
        if isinstance(price, dict) and price.get("id"):
            return str(price["id"])
        if item.get("price_id"):
            return str(item["price_id"])
    return None


def _plan_from_paddle_data(data: dict) -> str:
    custom = data.get("custom_data") or {}
    if isinstance(custom, dict):
        plan = custom.get("plan_type")
        if plan in (db.PLAN_INDIVIDUAL, db.PLAN_ENTERPRISE):
            return plan
    return paddle_config.plan_for_price_id(_extract_price_id_from_transaction(data))


async def _resolve_customer_email(data: dict, customer_id: str | None) -> tuple[str | None, str | None]:
    custom = data.get("custom_data") if isinstance(data.get("custom_data"), dict) else {}
    email = None
    name = None
    customer_obj = data.get("customer")
    if isinstance(customer_obj, dict):
        email = customer_obj.get("email") or email
        name = customer_obj.get("name") or name
    if isinstance(custom, dict):
        email = custom.get("email") or email
        name = custom.get("name") or name
    if (not email) and customer_id:
        fetched = paddle_config.fetch_customer(customer_id)
        if fetched:
            email = fetched.get("email") or email
            name = fetched.get("name") or name
    if email:
        email = str(email).strip().lower()
    if name:
        name = sanitize_text(str(name), max_length=200)
    return email, name


def _create_paddle_checkout(plan_type: str, payload: CheckoutRequest) -> CheckoutResponse:
    if not paddle_config.is_configured():
        raise HTTPException(
            status_code=503,
            detail="Paddle is not configured (missing PADDLE_API_KEY or PADDLE_PRICE_ID_*).",
        )
    try:
        data = paddle_config.create_checkout_transaction(
            plan_type=plan_type,
            success_url=payload.success_url,
            customer_email=str(payload.email).strip().lower() if payload.email else None,
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception("Paddle checkout create failed")
        raise HTTPException(status_code=502, detail=f"Paddle checkout failed: {exc}") from exc
    checkout = data.get("checkout") if isinstance(data.get("checkout"), dict) else {}
    url = (checkout or {}).get("url")
    if not url:
        raise HTTPException(status_code=502, detail="Paddle did not return a checkout URL")
    return CheckoutResponse(
        checkout_url=str(url),
        transaction_id=str(data["id"]) if data.get("id") else None,
    )


@app.get("/checkout/config", response_model=CheckoutConfigResponse)
async def checkout_config():
    env = "sandbox" if paddle_config.is_sandbox() else "production"
    return CheckoutConfigResponse(
        configured=paddle_config.is_configured() or bool(paddle_config.PADDLE_CLIENT_TOKEN),
        environment=env,  # type: ignore[arg-type]
        client_token=paddle_config.PADDLE_CLIENT_TOKEN or None,
        price_id_individual=paddle_config.PADDLE_PRICE_ID_INDIVIDUAL or None,
        price_id_enterprise=paddle_config.PADDLE_PRICE_ID_ENTERPRISE or None,
    )


@app.post("/checkout/individual", response_model=CheckoutResponse)
async def checkout_individual(payload: CheckoutRequest):
    return _create_paddle_checkout(db.PLAN_INDIVIDUAL, payload)


@app.post("/checkout/enterprise", response_model=CheckoutResponse)
async def checkout_enterprise(payload: CheckoutRequest):
    return _create_paddle_checkout(db.PLAN_ENTERPRISE, payload)


async def _provision_from_paddle(event_type: str, data: dict, customer_id: str | None) -> tuple[dict | None, str]:
    email, name = await _resolve_customer_email(data, customer_id)
    plan_type = _plan_from_paddle_data(data)
    existing = await db.get_user_by_paddle_customer(customer_id) if customer_id else None
    if existing:
        user = await db.reactivate_user_license(
            existing["id"], plan_type=plan_type, paddle_customer_id=customer_id
        )
        return user, "renewed"
    if email and await db.get_user_by_email(email):
        prior = await db.get_user_by_email(email)
        user = await db.reactivate_user_license(
            prior["id"], plan_type=plan_type, paddle_customer_id=customer_id
        )
        return user, "renewed_email"
    if email:
        user = await db.create_user(
            email=email,
            name=name or email.split("@")[0],
            plan_type=plan_type,
            paddle_customer_id=customer_id,
        )
        return user, "created"
    logger.warning("[paddle] %s without resolvable email (customer=%s)", event_type, customer_id)
    return None, "noop"


async def handle_paddle_event(event: dict) -> dict:
    event_type = event.get("event_type") or event.get("type") or ""
    data = event.get("data") if isinstance(event.get("data"), dict) else {}
    event_id = event.get("event_id") or event.get("notification_id")
    customer_id = data.get("customer_id")
    if customer_id is not None:
        customer_id = str(customer_id)

    user_id: str | None = None
    action = "ignored"

    if event_type in ("transaction.completed", "subscription.activated"):
        user, action = await _provision_from_paddle(event_type, data, customer_id)
        if user:
            user_id = str(user["id"])
            logger.info(
                "[paddle] %s -> user %s (%s) action=%s",
                event_type, user["id"], user["email"], action,
            )
    elif event_type in ("subscription.past_due", "transaction.payment_failed"):
        user = await db.get_user_by_paddle_customer(customer_id) if customer_id else None
        if user:
            await db.update_status(user["id"], db.STATUS_PAUSED)
            user_id = str(user["id"])
            action = "paused"
        else:
            action = "noop"
    elif event_type in ("subscription.canceled", "subscription.paused"):
        user = await db.get_user_by_paddle_customer(customer_id) if customer_id else None
        if user:
            new_status = db.STATUS_PAUSED if event_type == "subscription.paused" else db.STATUS_EXPIRED
            await db.update_status(user["id"], new_status)
            user_id = str(user["id"])
            action = "paused" if new_status == db.STATUS_PAUSED else "expired"
        else:
            action = "noop"

    try:
        await db.record_paddle_webhook_event(
            event_type=str(event_type),
            event_id=str(event_id) if event_id else None,
            paddle_customer_id=customer_id,
            user_id=user_id,
            payload=json.dumps(event)[:50_000],
        )
    except Exception:  # noqa: BLE001
        logger.exception("Failed to persist paddle webhook audit row")

    return {"action": action, "event_type": event_type, "user_id": user_id}


@app.post("/webhook/paddle")
async def paddle_webhook(request: Request):
    if not paddle_config.is_webhook_configured():
        raise HTTPException(status_code=503, detail="Paddle webhook secret not configured")
    raw = await request.body()
    sig_header = request.headers.get("paddle-signature") or request.headers.get("Paddle-Signature", "")
    if not paddle_config.verify_webhook_signature(raw, sig_header):
        raise HTTPException(status_code=401, detail="Invalid Paddle signature")
    try:
        event = json.loads(raw.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON payload") from exc
    if not isinstance(event, dict):
        raise HTTPException(status_code=400, detail="Invalid event payload")
    result = await handle_paddle_event(event)
    return {"ok": True, **result}


# ---------------------------------------------------------------------------
# Retired Stripe webhook (410 Gone)
# ---------------------------------------------------------------------------

@app.post("/webhook/stripe", response_model=GoneResponse, status_code=410)
async def stripe_webhook_gone():
    return GoneResponse(detail=_STRIPE_GONE, alternative=_STRIPE_GONE)
