"""
backend/schemas.py
Pydantic request/response models for the SaaS API. IDs are UUID strings
(Supabase/Postgres uuid), timestamps are tz-aware datetimes.

Strict validation enforces least-privilege input boundaries — oversized or
malformed payloads are rejected before reaching the database layer.
"""

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, EmailStr, Field, field_validator

# --- Field length caps (mitigate buffer-style abuse and log bloat) ---
MAX_NAME_LENGTH = 200
MAX_EMAIL_LENGTH = 254  # RFC 5321
MAX_URL_LENGTH = 2048
MAX_TOKEN_LENGTH = 128
MAX_PLAN_TYPE_LENGTH = 32
MAX_DESCRIPTION_LENGTH = 2000
MAX_MESSAGE_LENGTH = 4000
MAX_ORG_NAME_LENGTH = 200
MAX_INVOICE_NUMBER_LENGTH = 32
MAX_CURRENCY_LENGTH = 8

VALID_PLAN_TYPES = ("individual", "enterprise")


class UserCreate(BaseModel):
    email: EmailStr = Field(max_length=MAX_EMAIL_LENGTH)
    name: str = Field(min_length=1, max_length=MAX_NAME_LENGTH)
    plan_type: Literal["individual", "enterprise"] = "individual"

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        return v.strip()


class EnterpriseInvite(BaseModel):
    email: EmailStr = Field(max_length=MAX_EMAIL_LENGTH)
    name: str = Field(min_length=1, max_length=MAX_NAME_LENGTH)

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        return v.strip()


class UserOut(BaseModel):
    id: str = Field(max_length=36)
    email: str = Field(max_length=MAX_EMAIL_LENGTH)
    name: Optional[str] = Field(default=None, max_length=MAX_NAME_LENGTH)
    plan_type: str = Field(max_length=MAX_PLAN_TYPE_LENGTH)
    access_token: str = Field(max_length=MAX_TOKEN_LENGTH)
    stripe_customer_id: Optional[str] = Field(default=None, max_length=255)
    parent_enterprise_id: Optional[str] = Field(default=None, max_length=36)
    organization_id: Optional[str] = Field(default=None, max_length=36)
    created_at: datetime
    expires_at: datetime
    status: str = Field(max_length=32)
    days_remaining: int = Field(ge=0)


class ValidateResponse(BaseModel):
    valid: bool
    days_remaining: int = Field(ge=0)
    plan_type: str = Field(max_length=MAX_PLAN_TYPE_LENGTH)
    status: str = Field(max_length=32)


class AdminVerifyResponse(BaseModel):
    ok: bool = True


class AdminStats(BaseModel):
    total_users: int = Field(ge=0)
    total_active: int = Field(ge=0)
    pending_renewals: int = Field(ge=0)
    paused: int = Field(ge=0)
    revoked: int = Field(ge=0)
    active_individual: int = Field(ge=0)
    active_enterprise: int = Field(ge=0)


# --- Organizations ----------------------------------------------------------


class OrganizationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=MAX_ORG_NAME_LENGTH)
    billing_email: EmailStr = Field(max_length=MAX_EMAIL_LENGTH)
    contact_name: Optional[str] = Field(default=None, max_length=MAX_NAME_LENGTH)

    @field_validator("name", "contact_name")
    @classmethod
    def strip_optional_text(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class OrganizationUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=MAX_ORG_NAME_LENGTH)
    billing_email: Optional[EmailStr] = Field(default=None, max_length=MAX_EMAIL_LENGTH)
    contact_name: Optional[str] = Field(default=None, max_length=MAX_NAME_LENGTH)
    status: Optional[Literal["active", "inactive"]] = None

    @field_validator("name", "contact_name")
    @classmethod
    def strip_optional_text(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class OrganizationOut(BaseModel):
    id: str = Field(max_length=36)
    name: str = Field(max_length=MAX_ORG_NAME_LENGTH)
    billing_email: str = Field(max_length=MAX_EMAIL_LENGTH)
    contact_name: Optional[str] = Field(default=None, max_length=MAX_NAME_LENGTH)
    status: str = Field(max_length=32)
    created_at: datetime


# --- Invoices ---------------------------------------------------------------


class InvoiceLineItem(BaseModel):
    description: str = Field(min_length=1, max_length=MAX_DESCRIPTION_LENGTH)
    amount_cents: int = Field(ge=0)
    quantity: int = Field(default=1, ge=1, le=10_000)


class InvoiceCreate(BaseModel):
    org_id: str = Field(min_length=1, max_length=36)
    amount_cents: int = Field(ge=0)
    currency: Literal["USD"] = "USD"
    description: Optional[str] = Field(default=None, max_length=MAX_DESCRIPTION_LENGTH)
    due_at: Optional[datetime] = None
    line_items: Optional[list[InvoiceLineItem]] = Field(default=None, max_length=50)

    @field_validator("description")
    @classmethod
    def strip_description(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class InvoiceOut(BaseModel):
    id: str = Field(max_length=36)
    org_id: str = Field(max_length=36)
    invoice_number: str = Field(max_length=MAX_INVOICE_NUMBER_LENGTH)
    amount_cents: int = Field(ge=0)
    currency: str = Field(max_length=MAX_CURRENCY_LENGTH)
    description: Optional[str] = Field(default=None, max_length=MAX_DESCRIPTION_LENGTH)
    line_items: Optional[list[Any]] = None
    status: str = Field(max_length=32)
    due_at: Optional[datetime] = None
    sent_at: Optional[datetime] = None
    paid_at: Optional[datetime] = None
    license_user_id: Optional[str] = Field(default=None, max_length=36)
    created_at: datetime


class InvoicePaidResponse(BaseModel):
    invoice: InvoiceOut
    access_token: str = Field(max_length=MAX_TOKEN_LENGTH)
    license_user: UserOut
    dashboard_hint: str


# --- Invoice requests (marketing leads) -------------------------------------


class InvoiceRequestCreate(BaseModel):
    org_name: str = Field(min_length=1, max_length=MAX_ORG_NAME_LENGTH)
    billing_email: EmailStr = Field(max_length=MAX_EMAIL_LENGTH)
    contact_name: Optional[str] = Field(default=None, max_length=MAX_NAME_LENGTH)
    message: Optional[str] = Field(default=None, max_length=MAX_MESSAGE_LENGTH)

    @field_validator("org_name", "contact_name", "message")
    @classmethod
    def strip_text(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class InvoiceRequestOut(BaseModel):
    id: str = Field(max_length=36)
    org_name: str = Field(max_length=MAX_ORG_NAME_LENGTH)
    contact_name: Optional[str] = Field(default=None, max_length=MAX_NAME_LENGTH)
    billing_email: str = Field(max_length=MAX_EMAIL_LENGTH)
    message: Optional[str] = Field(default=None, max_length=MAX_MESSAGE_LENGTH)
    status: str = Field(max_length=32)
    created_at: datetime


class InvoiceRequestStatusUpdate(BaseModel):
    status: Literal["new", "contacted", "invoiced", "closed"]


class GoneResponse(BaseModel):
    detail: str
    alternative: str = "Request enterprise access via /invoice-requests or the marketing site form."
