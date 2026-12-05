"""
backend/db.py
Async, cloud-native data-access layer for the Sports Analyzer SaaS.

PostgreSQL / Supabase ONLY. The previous local SQLite fallback (and its file
locks) has been removed as part of the Multi-Cloud migration — the FastAPI
engine now runs as a long-running Render Web Service that talks to a remote
Supabase Postgres cluster via `DATABASE_URL`.

All identity/time values (UUID id, access_token, created_at, expires_at,
default status) are generated in the application layer; the Postgres DDL below
(mirrored in supabase/schema.sql) also declares matching defaults as a
defense-in-depth safety net and is applied idempotently on startup.
"""

import os
import secrets
import uuid
from datetime import datetime, timezone

from databases import Database
from dateutil.relativedelta import relativedelta

# ---------------------------------------------------------------------------
# Configuration — Postgres/Supabase only
# ---------------------------------------------------------------------------
LICENSE_MONTHS = 6

# Markers that indicate an unconfigured / template connection string.
_PLACEHOLDER_MARKERS = (
    "YOUR_PROJECT_REF",
    "PASTE_YOUR",
    "PASTE_YOUR_SUPABASE_CONNECTION_STRING_HERE",
    "changeme",
    "<",
)


def _normalize_db_url(raw: str) -> str:
    """Normalize a Supabase/Postgres URL to the async (asyncpg) driver form
    that the `databases` library requires."""
    raw = raw.strip().strip('"').strip("'")
    if raw.startswith("postgres://"):
        raw = "postgresql://" + raw[len("postgres://"):]
    if raw.startswith("postgresql://"):
        raw = "postgresql+asyncpg://" + raw[len("postgresql://"):]
    return raw


def _is_placeholder(raw: str) -> bool:
    # sqlite+aiosqlite is allowed for local pytest; production uses Postgres.
    if not raw or any(m in raw for m in _PLACEHOLDER_MARKERS):
        return True
    if raw.startswith("sqlite") and not raw.startswith("sqlite+aiosqlite"):
        return True
    return False


# Resolve lazily so the module (and the /api/healthcheck route) can import even
# before a real DATABASE_URL is configured; connect() raises a clear error.
_RAW_DATABASE_URL = os.environ.get("DATABASE_URL", "").strip().strip('"').strip("'")
DATABASE_URL = _normalize_db_url(_RAW_DATABASE_URL) if _RAW_DATABASE_URL else ""


def _valid_identifier(name: str) -> bool:
    import re
    return bool(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name))


# Optional dedicated Postgres schema. Left unset in production (defaults to the
# standard `public` schema, behavior unchanged). Isolated test runs set
# DB_SCHEMA to a throwaway schema so they never touch production tables.
DB_SCHEMA = os.environ.get("DB_SCHEMA", "").strip() or None
if DB_SCHEMA and not _valid_identifier(DB_SCHEMA):
    raise RuntimeError(f"DB_SCHEMA must be a simple SQL identifier, got: {DB_SCHEMA!r}")


def _build_database() -> Database | None:
    """Build the Database for a well-formed, non-placeholder URL (else None)."""
    if not DATABASE_URL or _is_placeholder(_RAW_DATABASE_URL):
        return None
    options: dict = {}
    if DB_SCHEMA:
        # asyncpg applies this to every pooled connection so all DDL/DML lands
        # in the dedicated schema first, falling back to public for extensions.
        options["server_settings"] = {"search_path": f"{DB_SCHEMA},public"}
    return Database(DATABASE_URL, **options)


database: Database | None = _build_database()

# ---------------------------------------------------------------------------
# Domain constants
# ---------------------------------------------------------------------------
PLAN_INDIVIDUAL = "individual"
PLAN_ENTERPRISE = "enterprise"
VALID_PLANS = {PLAN_INDIVIDUAL, PLAN_ENTERPRISE}

STATUS_ACTIVE = "active"
STATUS_PAUSED = "paused"
STATUS_EXPIRED = "expired"
STATUS_REVOKED = "revoked"
VALID_STATUSES = {STATUS_ACTIVE, STATUS_PAUSED, STATUS_EXPIRED, STATUS_REVOKED}

USER_COLUMNS = [
    "id", "email", "name", "plan_type", "access_token", "stripe_customer_id",
    "paddle_customer_id", "parent_enterprise_id", "organization_id",
    "created_at", "expires_at", "status",
]

ORG_STATUS_ACTIVE = "active"
ORG_STATUS_INACTIVE = "inactive"
VALID_ORG_STATUSES = {ORG_STATUS_ACTIVE, ORG_STATUS_INACTIVE}

INVOICE_STATUS_DRAFT = "draft"
INVOICE_STATUS_SENT = "sent"
INVOICE_STATUS_PAID = "paid"
INVOICE_STATUS_VOID = "void"
VALID_INVOICE_STATUSES = {
    INVOICE_STATUS_DRAFT,
    INVOICE_STATUS_SENT,
    INVOICE_STATUS_PAID,
    INVOICE_STATUS_VOID,
}

INVOICE_REQUEST_STATUS_NEW = "new"
INVOICE_REQUEST_STATUS_CONTACTED = "contacted"
INVOICE_REQUEST_STATUS_INVOICED = "invoiced"
INVOICE_REQUEST_STATUS_CLOSED = "closed"
VALID_INVOICE_REQUEST_STATUSES = {
    INVOICE_REQUEST_STATUS_NEW,
    INVOICE_REQUEST_STATUS_CONTACTED,
    INVOICE_REQUEST_STATUS_INVOICED,
    INVOICE_REQUEST_STATUS_CLOSED,
}

# ---------------------------------------------------------------------------
# PostgreSQL schema (idempotent). Applied on startup and by backend/init_db.py.
# The canonical copy also lives in supabase/schema.sql for manual review.
# ---------------------------------------------------------------------------
SCHEMA_STATEMENTS: list[str] = [
    # --- organizations (B2B billing) ----------------------------------------
    """
    CREATE TABLE IF NOT EXISTS organizations (
        id             TEXT PRIMARY KEY,
        name           TEXT NOT NULL,
        billing_email  TEXT NOT NULL,
        contact_name   TEXT,
        status         TEXT NOT NULL DEFAULT 'active'
                           CHECK (status IN ('active','inactive')),
        created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
    );
    """,
    "CREATE INDEX IF NOT EXISTS idx_orgs_billing_email ON organizations (billing_email);",
    "CREATE INDEX IF NOT EXISTS idx_orgs_status ON organizations (status);",
    # --- user profiles ------------------------------------------------------
    """
    CREATE TABLE IF NOT EXISTS users (
        id                   TEXT PRIMARY KEY,
        email                TEXT NOT NULL UNIQUE,
        name                 TEXT,
        plan_type            TEXT NOT NULL DEFAULT 'individual'
                                 CHECK (plan_type IN ('individual','enterprise')),
        access_token         TEXT NOT NULL UNIQUE,
        stripe_customer_id   TEXT,
        paddle_customer_id   TEXT,
        parent_enterprise_id TEXT REFERENCES users(id),
        organization_id      TEXT REFERENCES organizations(id),
        created_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
        expires_at           TIMESTAMPTZ NOT NULL,
        status               TEXT NOT NULL DEFAULT 'active'
                                 CHECK (status IN ('active','paused','expired','revoked'))
    );
    """,
    # Existing deployments created users before organization_id / paddle columns.
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS organization_id TEXT REFERENCES organizations(id);",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS paddle_customer_id TEXT;",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_access_token ON users (access_token);",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email ON users (email);",
    "CREATE INDEX IF NOT EXISTS idx_users_status ON users (status);",
    "CREATE INDEX IF NOT EXISTS idx_users_parent ON users (parent_enterprise_id);",
    "CREATE INDEX IF NOT EXISTS idx_users_stripe_cust ON users (stripe_customer_id);",
    "CREATE INDEX IF NOT EXISTS idx_users_paddle_cust ON users (paddle_customer_id);",
    "CREATE INDEX IF NOT EXISTS idx_users_organization ON users (organization_id);",
    # --- invoices (optional B2B admin; self-serve uses Paddle) -------
    """
    CREATE TABLE IF NOT EXISTS invoices (
        id              TEXT PRIMARY KEY,
        org_id          TEXT NOT NULL REFERENCES organizations(id),
        invoice_number  TEXT NOT NULL UNIQUE,
        amount_cents    INTEGER NOT NULL CHECK (amount_cents >= 0),
        currency        TEXT NOT NULL DEFAULT 'USD',
        description     TEXT,
        line_items      JSONB,
        status          TEXT NOT NULL DEFAULT 'draft'
                            CHECK (status IN ('draft','sent','paid','void')),
        due_at          TIMESTAMPTZ,
        sent_at         TIMESTAMPTZ,
        paid_at         TIMESTAMPTZ,
        license_user_id TEXT REFERENCES users(id),
        created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
    );
    """,
    "CREATE INDEX IF NOT EXISTS idx_invoices_org ON invoices (org_id);",
    "CREATE INDEX IF NOT EXISTS idx_invoices_status ON invoices (status);",
    "CREATE INDEX IF NOT EXISTS idx_invoices_number ON invoices (invoice_number);",
    # --- marketing invoice / enterprise access requests ---------------------
    """
    CREATE TABLE IF NOT EXISTS invoice_requests (
        id             TEXT PRIMARY KEY,
        org_name       TEXT NOT NULL,
        contact_name   TEXT,
        billing_email  TEXT NOT NULL,
        message        TEXT,
        status         TEXT NOT NULL DEFAULT 'new'
                           CHECK (status IN ('new','contacted','invoiced','closed')),
        created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
    );
    """,
    "CREATE INDEX IF NOT EXISTS idx_invoice_requests_status ON invoice_requests (status);",
    "CREATE INDEX IF NOT EXISTS idx_invoice_requests_email ON invoice_requests (billing_email);",
    # --- legacy Stripe webhook audit (unused; kept for historical rows) ----
    """
    CREATE TABLE IF NOT EXISTS stripe_webhook_events (
        id                 TEXT PRIMARY KEY,
        event_id           TEXT UNIQUE,
        event_type         TEXT NOT NULL,
        stripe_customer_id TEXT,
        user_id            TEXT REFERENCES users(id),
        payload            JSONB,
        received_at        TIMESTAMPTZ NOT NULL DEFAULT now()
    );
    """,
    "CREATE INDEX IF NOT EXISTS idx_webhook_event_type ON stripe_webhook_events (event_type);",
    "CREATE INDEX IF NOT EXISTS idx_webhook_customer ON stripe_webhook_events (stripe_customer_id);",
    # --- Paddle webhook audit ----------------------------------------------
    """
    CREATE TABLE IF NOT EXISTS paddle_webhook_events (
        id                  TEXT PRIMARY KEY,
        event_id            TEXT UNIQUE,
        event_type          TEXT NOT NULL,
        paddle_customer_id  TEXT,
        user_id             TEXT REFERENCES users(id),
        payload             JSONB,
        received_at         TIMESTAMPTZ NOT NULL DEFAULT now()
    );
    """,
    "CREATE INDEX IF NOT EXISTS idx_paddle_webhook_event_type ON paddle_webhook_events (event_type);",
    "CREATE INDEX IF NOT EXISTS idx_paddle_webhook_customer ON paddle_webhook_events (paddle_customer_id);",
    # --- match telemetry analytics logs ------------------------------------
    """
    CREATE TABLE IF NOT EXISTS match_telemetry (
        id               TEXT PRIMARY KEY,
        user_id          TEXT REFERENCES users(id),
        event_name       TEXT NOT NULL,
        fighter_a        TEXT,
        fighter_b        TEXT,
        predicted_winner TEXT,
        confidence       DOUBLE PRECISION,
        metadata         JSONB,
        created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
    );
    """,
    "CREATE INDEX IF NOT EXISTS idx_telemetry_created ON match_telemetry (created_at);",
    "CREATE INDEX IF NOT EXISTS idx_telemetry_user ON match_telemetry (user_id);",
]

# Tables the migration/verification step expects to exist afterwards.
EXPECTED_TABLES = (
    "organizations",
    "users",
    "invoices",
    "invoice_requests",
    "stripe_webhook_events",
    "paddle_webhook_events",
    "match_telemetry",
)


# ---------------------------------------------------------------------------
# Time / identity helpers
# ---------------------------------------------------------------------------
def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def default_expiry(created: datetime | None = None) -> datetime:
    return (created or now_utc()) + relativedelta(months=LICENSE_MONTHS)


def generate_access_token() -> str:
    return secrets.token_urlsafe(32)


def new_uuid() -> str:
    return str(uuid.uuid4())


def parse_dt(value) -> datetime:
    """Normalize a timestamp to a tz-aware UTC datetime (asyncpg returns
    datetime objects; ISO strings are tolerated for safety)."""
    if isinstance(value, datetime):
        dt = value
    else:
        dt = datetime.fromisoformat(str(value))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def days_remaining(expires_at) -> int:
    delta = parse_dt(expires_at) - now_utc()
    secs = delta.total_seconds()
    return int(secs // 86400) if secs > 0 else 0


def is_valid_row(row) -> bool:
    return row["status"] == STATUS_ACTIVE and parse_dt(row["expires_at"]) > now_utc()


# ---------------------------------------------------------------------------
# Connection lifecycle
# ---------------------------------------------------------------------------
def _require_database() -> Database:
    if database is None:
        raise RuntimeError(
            "DATABASE_URL is not configured with a real Supabase/Postgres "
            "connection string. Set DATABASE_URL (e.g. in .env.local or the "
            "Render service env) to postgresql://<user>:<pass>@<host>:5432/postgres "
            "before connecting."
        )
    return database


async def ensure_schema() -> None:
    """Idempotently create all required Postgres tables + indexes (within
    DB_SCHEMA if configured, otherwise the default public schema)."""
    db = _require_database()
    if DB_SCHEMA and not DATABASE_URL.startswith("sqlite"):
        await db.execute(f'CREATE SCHEMA IF NOT EXISTS "{DB_SCHEMA}"')
    for statement in SCHEMA_STATEMENTS:
        sql = statement
        if DATABASE_URL.startswith("sqlite"):
            sql = (
                sql.replace("JSONB", "TEXT")
                .replace("TIMESTAMPTZ", "TEXT")
                .replace("DOUBLE PRECISION", "REAL")
                .replace("DEFAULT now()", "DEFAULT CURRENT_TIMESTAMP")
            )
            if "CREATE SCHEMA" in sql or "to_regclass" in sql:
                continue
            if "ADD COLUMN IF NOT EXISTS" in sql:
                # Best-effort; ignore failures on older SQLite.
                try:
                    await db.execute(sql)
                except Exception:
                    pass
                continue
        await db.execute(sql)


async def verify_schema() -> dict[str, bool]:
    """Return {table_name: exists} for each expected table (via to_regclass)."""
    db = _require_database()
    schema = DB_SCHEMA or "public"
    present: dict[str, bool] = {}
    for table in EXPECTED_TABLES:
        row = await db.fetch_one(
            "SELECT to_regclass(:qualified) AS oid",
            {"qualified": f"{schema}.{table}"},
        )
        present[table] = bool(row and row["oid"] is not None)
    return present


async def connect() -> None:
    db = _require_database()
    await db.connect()
    await ensure_schema()


async def disconnect() -> None:
    if database is not None:
        await database.disconnect()


# ---------------------------------------------------------------------------
# Repository functions
# ---------------------------------------------------------------------------
_INSERT_SQL = """
INSERT INTO users (
    id, email, name, plan_type, access_token, stripe_customer_id,
    paddle_customer_id, parent_enterprise_id, organization_id,
    created_at, expires_at, status
) VALUES (
    :id, :email, :name, :plan_type, :access_token, :stripe_customer_id,
    :paddle_customer_id, :parent_enterprise_id, :organization_id,
    :created_at, :expires_at, :status
)
"""


async def create_user(
    email: str,
    name: str | None,
    plan_type: str = PLAN_INDIVIDUAL,
    expires_at: datetime | None = None,
    parent_enterprise_id: str | None = None,
    organization_id: str | None = None,
    stripe_customer_id: str | None = None,
    paddle_customer_id: str | None = None,
    status: str = STATUS_ACTIVE,
    access_token: str | None = None,
) -> dict:
    db = _require_database()
    created = now_utc()
    expires = expires_at or default_expiry(created)
    uid = new_uuid()
    values = {
        "id": uid,
        "email": email,
        "name": name,
        "plan_type": plan_type,
        "access_token": access_token or generate_access_token(),
        "stripe_customer_id": stripe_customer_id,
        "paddle_customer_id": paddle_customer_id,
        "parent_enterprise_id": parent_enterprise_id,
        "organization_id": organization_id,
        "created_at": created,
        "expires_at": expires,
        "status": status,
    }
    await db.execute(_INSERT_SQL, values)
    return await get_user(uid)


async def list_users() -> list[dict]:
    db = _require_database()
    rows = await db.fetch_all("SELECT * FROM users ORDER BY created_at ASC")
    return [dict(r) for r in rows]


async def get_user(user_id: str) -> dict | None:
    db = _require_database()
    row = await db.fetch_one(
        "SELECT * FROM users WHERE id = :id", {"id": user_id}
    )
    return dict(row) if row else None


async def get_user_by_token(access_token: str) -> dict | None:
    db = _require_database()
    row = await db.fetch_one(
        "SELECT * FROM users WHERE access_token = :t", {"t": access_token}
    )
    return dict(row) if row else None


async def get_user_by_email(email: str) -> dict | None:
    db = _require_database()
    row = await db.fetch_one(
        "SELECT * FROM users WHERE email = :e", {"e": email}
    )
    return dict(row) if row else None


async def get_user_by_stripe_customer(customer_id: str) -> dict | None:
    db = _require_database()
    row = await db.fetch_one(
        "SELECT * FROM users WHERE stripe_customer_id = :c", {"c": customer_id}
    )
    return dict(row) if row else None


async def get_user_by_paddle_customer(customer_id: str) -> dict | None:
    db = _require_database()
    row = await db.fetch_one(
        "SELECT * FROM users WHERE paddle_customer_id = :c", {"c": customer_id}
    )
    return dict(row) if row else None


async def set_paddle_customer_id(user_id: str, paddle_customer_id: str) -> dict | None:
    db = _require_database()
    await db.execute(
        "UPDATE users SET paddle_customer_id = :c WHERE id = :id",
        {"c": paddle_customer_id, "id": user_id},
    )
    return await get_user(user_id)


async def reactivate_user_license(
    user_id: str,
    *,
    plan_type: str | None = None,
    paddle_customer_id: str | None = None,
    expires_at: datetime | None = None,
) -> dict | None:
    db = _require_database()
    sets = ["status = :status", "expires_at = :expires_at"]
    values: dict = {
        "id": user_id,
        "status": STATUS_ACTIVE,
        "expires_at": expires_at or default_expiry(),
    }
    if plan_type is not None:
        sets.append("plan_type = :plan_type")
        values["plan_type"] = plan_type
    if paddle_customer_id is not None:
        sets.append("paddle_customer_id = :paddle_customer_id")
        values["paddle_customer_id"] = paddle_customer_id
    await db.execute(
        f"UPDATE users SET {', '.join(sets)} WHERE id = :id",
        values,
    )
    return await get_user(user_id)


async def update_status(user_id: str, status: str) -> dict | None:
    db = _require_database()
    await db.execute(
        "UPDATE users SET status = :s WHERE id = :id",
        {"s": status, "id": user_id},
    )
    return await get_user(user_id)


async def attach_user_to_organization(
    user_id: str,
    organization_id: str,
    *,
    status: str | None = None,
    plan_type: str | None = None,
    expires_at: datetime | None = None,
) -> dict | None:
    """Link a license user to an organization and optionally reactivate."""
    db = _require_database()
    sets = ["organization_id = :organization_id"]
    values: dict = {"id": user_id, "organization_id": organization_id}
    if status is not None:
        sets.append("status = :status")
        values["status"] = status
    if plan_type is not None:
        sets.append("plan_type = :plan_type")
        values["plan_type"] = plan_type
    if expires_at is not None:
        sets.append("expires_at = :expires_at")
        values["expires_at"] = expires_at
    await db.execute(
        f"UPDATE users SET {', '.join(sets)} WHERE id = :id",
        values,
    )
    return await get_user(user_id)


# ---------------------------------------------------------------------------
# Organizations
# ---------------------------------------------------------------------------
async def create_organization(
    name: str,
    billing_email: str,
    contact_name: str | None = None,
    status: str = ORG_STATUS_ACTIVE,
) -> dict:
    db = _require_database()
    oid = new_uuid()
    await db.execute(
        """
        INSERT INTO organizations (id, name, billing_email, contact_name, status, created_at)
        VALUES (:id, :name, :billing_email, :contact_name, :status, :created_at)
        """,
        {
            "id": oid,
            "name": name,
            "billing_email": billing_email,
            "contact_name": contact_name,
            "status": status,
            "created_at": now_utc(),
        },
    )
    return await get_organization(oid)


async def list_organizations() -> list[dict]:
    db = _require_database()
    rows = await db.fetch_all(
        "SELECT * FROM organizations ORDER BY created_at DESC"
    )
    return [dict(r) for r in rows]


async def get_organization(org_id: str) -> dict | None:
    db = _require_database()
    row = await db.fetch_one(
        "SELECT * FROM organizations WHERE id = :id", {"id": org_id}
    )
    return dict(row) if row else None


async def update_organization(
    org_id: str,
    *,
    name: str | None = None,
    billing_email: str | None = None,
    contact_name: str | None = None,
    status: str | None = None,
) -> dict | None:
    existing = await get_organization(org_id)
    if existing is None:
        return None
    db = _require_database()
    values = {
        "id": org_id,
        "name": name if name is not None else existing["name"],
        "billing_email": (
            billing_email if billing_email is not None else existing["billing_email"]
        ),
        "contact_name": (
            contact_name if contact_name is not None else existing.get("contact_name")
        ),
        "status": status if status is not None else existing["status"],
    }
    await db.execute(
        """
        UPDATE organizations
        SET name = :name,
            billing_email = :billing_email,
            contact_name = :contact_name,
            status = :status
        WHERE id = :id
        """,
        values,
    )
    return await get_organization(org_id)


# ---------------------------------------------------------------------------
# Invoices
# ---------------------------------------------------------------------------
async def next_invoice_number() -> str:
    """Allocate INV-YYYY-#### using the count of invoices created this UTC year."""
    db = _require_database()
    year = now_utc().year
    prefix = f"INV-{year}-"
    row = await db.fetch_one(
        """
        SELECT COUNT(*) AS n
        FROM invoices
        WHERE invoice_number LIKE :prefix
        """,
        {"prefix": f"{prefix}%"},
    )
    seq = int(row["n"] if row else 0) + 1
    return f"{prefix}{seq:04d}"


async def create_invoice(
    org_id: str,
    amount_cents: int,
    *,
    currency: str = "USD",
    description: str | None = None,
    due_at: datetime | None = None,
    line_items: str | None = None,
    status: str = INVOICE_STATUS_DRAFT,
) -> dict:
    db = _require_database()
    iid = new_uuid()
    number = await next_invoice_number()
    await db.execute(
        """
        INSERT INTO invoices (
            id, org_id, invoice_number, amount_cents, currency, description,
            line_items, status, due_at, sent_at, paid_at, license_user_id, created_at
        ) VALUES (
            :id, :org_id, :invoice_number, :amount_cents, :currency, :description,
            CAST(:line_items AS JSONB), :status, :due_at, NULL, NULL, NULL, :created_at
        )
        """,
        {
            "id": iid,
            "org_id": org_id,
            "invoice_number": number,
            "amount_cents": amount_cents,
            "currency": currency.upper(),
            "description": description,
            "line_items": line_items,
            "status": status,
            "due_at": due_at,
            "created_at": now_utc(),
        },
    )
    return await get_invoice(iid)


async def list_invoices(org_id: str | None = None) -> list[dict]:
    db = _require_database()
    if org_id:
        rows = await db.fetch_all(
            "SELECT * FROM invoices WHERE org_id = :org_id ORDER BY created_at DESC",
            {"org_id": org_id},
        )
    else:
        rows = await db.fetch_all(
            "SELECT * FROM invoices ORDER BY created_at DESC"
        )
    return [dict(r) for r in rows]


async def get_invoice(invoice_id: str) -> dict | None:
    db = _require_database()
    row = await db.fetch_one(
        "SELECT * FROM invoices WHERE id = :id", {"id": invoice_id}
    )
    return dict(row) if row else None


async def mark_invoice_sent(invoice_id: str) -> dict | None:
    db = _require_database()
    await db.execute(
        """
        UPDATE invoices
        SET status = :status, sent_at = :sent_at
        WHERE id = :id
        """,
        {
            "id": invoice_id,
            "status": INVOICE_STATUS_SENT,
            "sent_at": now_utc(),
        },
    )
    return await get_invoice(invoice_id)


async def mark_invoice_paid(
    invoice_id: str,
    *,
    license_user_id: str | None = None,
) -> dict | None:
    db = _require_database()
    await db.execute(
        """
        UPDATE invoices
        SET status = :status, paid_at = :paid_at, license_user_id = :license_user_id
        WHERE id = :id
        """,
        {
            "id": invoice_id,
            "status": INVOICE_STATUS_PAID,
            "paid_at": now_utc(),
            "license_user_id": license_user_id,
        },
    )
    return await get_invoice(invoice_id)


async def void_invoice(invoice_id: str) -> dict | None:
    db = _require_database()
    await db.execute(
        "UPDATE invoices SET status = :status WHERE id = :id",
        {"id": invoice_id, "status": INVOICE_STATUS_VOID},
    )
    return await get_invoice(invoice_id)


# ---------------------------------------------------------------------------
# Invoice requests (marketing leads)
# ---------------------------------------------------------------------------
async def create_invoice_request(
    org_name: str,
    billing_email: str,
    *,
    contact_name: str | None = None,
    message: str | None = None,
) -> dict:
    db = _require_database()
    rid = new_uuid()
    await db.execute(
        """
        INSERT INTO invoice_requests (
            id, org_name, contact_name, billing_email, message, status, created_at
        ) VALUES (
            :id, :org_name, :contact_name, :billing_email, :message, :status, :created_at
        )
        """,
        {
            "id": rid,
            "org_name": org_name,
            "contact_name": contact_name,
            "billing_email": billing_email,
            "message": message,
            "status": INVOICE_REQUEST_STATUS_NEW,
            "created_at": now_utc(),
        },
    )
    return await get_invoice_request(rid)


async def list_invoice_requests() -> list[dict]:
    db = _require_database()
    rows = await db.fetch_all(
        "SELECT * FROM invoice_requests ORDER BY created_at DESC"
    )
    return [dict(r) for r in rows]


async def get_invoice_request(request_id: str) -> dict | None:
    db = _require_database()
    row = await db.fetch_one(
        "SELECT * FROM invoice_requests WHERE id = :id", {"id": request_id}
    )
    return dict(row) if row else None


async def update_invoice_request_status(request_id: str, status: str) -> dict | None:
    db = _require_database()
    await db.execute(
        "UPDATE invoice_requests SET status = :status WHERE id = :id",
        {"id": request_id, "status": status},
    )
    return await get_invoice_request(request_id)


# ---------------------------------------------------------------------------
# Auxiliary logging helpers (webhook audit + match telemetry)
# ---------------------------------------------------------------------------
async def record_webhook_event(
    event_type: str,
    event_id: str | None = None,
    stripe_customer_id: str | None = None,
    user_id: str | None = None,
    payload: str | None = None,
) -> None:
    db = _require_database()
    await db.execute(
        """
        INSERT INTO stripe_webhook_events (id, event_id, event_type,
            stripe_customer_id, user_id, payload)
        VALUES (:id, :event_id, :event_type, :stripe_customer_id, :user_id,
            CAST(:payload AS JSONB))
        ON CONFLICT (event_id) DO NOTHING
        """,
        {
            "id": new_uuid(),
            "event_id": event_id,
            "event_type": event_type,
            "stripe_customer_id": stripe_customer_id,
            "user_id": user_id,
            "payload": payload,
        },
    )




async def record_paddle_webhook_event(
    event_type: str,
    event_id: str | None = None,
    paddle_customer_id: str | None = None,
    user_id: str | None = None,
    payload: str | None = None,
) -> None:
    db = _require_database()
    await db.execute(
        """
        INSERT INTO paddle_webhook_events (id, event_id, event_type,
            paddle_customer_id, user_id, payload)
        VALUES (:id, :event_id, :event_type, :paddle_customer_id, :user_id,
            CAST(:payload AS JSONB))
        ON CONFLICT (event_id) DO NOTHING
        """,
        {
            "id": new_uuid(),
            "event_id": event_id,
            "event_type": event_type,
            "paddle_customer_id": paddle_customer_id,
            "user_id": user_id,
            "payload": payload,
        },
    )

async def log_match_telemetry(
    event_name: str,
    user_id: str | None = None,
    fighter_a: str | None = None,
    fighter_b: str | None = None,
    predicted_winner: str | None = None,
    confidence: float | None = None,
    metadata: str | None = None,
) -> None:
    db = _require_database()
    await db.execute(
        """
        INSERT INTO match_telemetry (id, user_id, event_name, fighter_a,
            fighter_b, predicted_winner, confidence, metadata)
        VALUES (:id, :user_id, :event_name, :fighter_a, :fighter_b,
            :predicted_winner, :confidence, CAST(:metadata AS JSONB))
        """,
        {
            "id": new_uuid(),
            "user_id": user_id,
            "event_name": event_name,
            "fighter_a": fighter_a,
            "fighter_b": fighter_b,
            "predicted_winner": predicted_winner,
            "confidence": confidence,
            "metadata": metadata,
        },
    )
