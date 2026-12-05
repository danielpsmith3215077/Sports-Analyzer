-- supabase/schema.sql
-- Canonical PostgreSQL schema for the Sports Analyzer SaaS (Supabase cluster).
-- Idempotent: safe to run repeatedly. Mirrored by backend/db.py SCHEMA_STATEMENTS
-- and applied automatically by backend/init_db.py / ensure_schema on startup.
--
-- Billing model: Paddle Billing self-serve checkout (+ optional org invoices).

-- ---------------------------------------------------------------------------
-- Organizations (B2B billing accounts)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS organizations (
    id             TEXT PRIMARY KEY,
    name           TEXT NOT NULL,
    billing_email  TEXT NOT NULL,
    contact_name   TEXT,
    status         TEXT NOT NULL DEFAULT 'active'
                       CHECK (status IN ('active','inactive')),
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_orgs_billing_email ON organizations (billing_email);
CREATE INDEX IF NOT EXISTS idx_orgs_status ON organizations (status);

-- ---------------------------------------------------------------------------
-- User profiles / licensing
-- ---------------------------------------------------------------------------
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

ALTER TABLE users ADD COLUMN IF NOT EXISTS organization_id TEXT REFERENCES organizations(id);

CREATE UNIQUE INDEX IF NOT EXISTS idx_users_access_token ON users (access_token);
CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email ON users (email);
CREATE INDEX IF NOT EXISTS idx_users_status ON users (status);
CREATE INDEX IF NOT EXISTS idx_users_parent ON users (parent_enterprise_id);
CREATE INDEX IF NOT EXISTS idx_users_stripe_cust ON users (stripe_customer_id);
ALTER TABLE users ADD COLUMN IF NOT EXISTS paddle_customer_id TEXT;
CREATE INDEX IF NOT EXISTS idx_users_paddle_cust ON users (paddle_customer_id);
CREATE INDEX IF NOT EXISTS idx_users_organization ON users (organization_id);

-- ---------------------------------------------------------------------------
-- Invoices (owner-sent org invoices)
-- ---------------------------------------------------------------------------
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

CREATE INDEX IF NOT EXISTS idx_invoices_org ON invoices (org_id);
CREATE INDEX IF NOT EXISTS idx_invoices_status ON invoices (status);
CREATE INDEX IF NOT EXISTS idx_invoices_number ON invoices (invoice_number);

-- ---------------------------------------------------------------------------
-- Marketing invoice / enterprise access requests
-- ---------------------------------------------------------------------------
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

CREATE INDEX IF NOT EXISTS idx_invoice_requests_status ON invoice_requests (status);
CREATE INDEX IF NOT EXISTS idx_invoice_requests_email ON invoice_requests (billing_email);

-- ---------------------------------------------------------------------------
-- Legacy Stripe payment webhook events (unused; retained for historical rows)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS stripe_webhook_events (
    id                 TEXT PRIMARY KEY,
    event_id           TEXT UNIQUE,
    event_type         TEXT NOT NULL,
    stripe_customer_id TEXT,
    user_id            TEXT REFERENCES users(id),
    payload            JSONB,
    received_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_webhook_event_type ON stripe_webhook_events (event_type);
CREATE INDEX IF NOT EXISTS idx_webhook_customer ON stripe_webhook_events (stripe_customer_id);

-- ---------------------------------------------------------------------------
-- Paddle Billing webhook events
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS paddle_webhook_events (
    id                  TEXT PRIMARY KEY,
    event_id            TEXT UNIQUE,
    event_type          TEXT NOT NULL,
    paddle_customer_id  TEXT,
    user_id             TEXT REFERENCES users(id),
    payload             JSONB,
    received_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_paddle_webhook_event_type ON paddle_webhook_events (event_type);
CREATE INDEX IF NOT EXISTS idx_paddle_webhook_customer ON paddle_webhook_events (paddle_customer_id);

-- ---------------------------------------------------------------------------
-- Match telemetry analytics logs
-- ---------------------------------------------------------------------------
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

CREATE INDEX IF NOT EXISTS idx_telemetry_created ON match_telemetry (created_at);
CREATE INDEX IF NOT EXISTS idx_telemetry_user ON match_telemetry (user_id);
