import { apiUrl } from "@/lib/api";
import { getAdminKey } from "@/lib/adminAuth";

export interface User {
  id: string;
  email: string;
  name: string | null;
  plan_type: string;
  access_token: string;
  paddle_customer_id: string | null;
  stripe_customer_id: string | null;
  parent_enterprise_id: string | null;
  organization_id: string | null;
  created_at: string;
  expires_at: string;
  status: string;
  days_remaining: number;
}

export interface AdminStats {
  total_users: number;
  total_active: number;
  pending_renewals: number;
  paused: number;
  revoked: number;
  active_individual: number;
  active_enterprise: number;
}

export interface Organization {
  id: string;
  name: string;
  billing_email: string;
  contact_name: string | null;
  status: string;
  created_at: string;
}

export interface Invoice {
  id: string;
  org_id: string;
  invoice_number: string;
  amount_cents: number;
  currency: string;
  description: string | null;
  line_items: unknown[] | null;
  status: string;
  due_at: string | null;
  sent_at: string | null;
  paid_at: string | null;
  license_user_id: string | null;
  created_at: string;
}

export interface InvoicePaidResult {
  invoice: Invoice;
  access_token: string;
  license_user: User;
  dashboard_hint: string;
}

export interface InvoiceRequest {
  id: string;
  org_name: string;
  contact_name: string | null;
  billing_email: string;
  message: string | null;
  status: string;
  created_at: string;
}

export class AdminApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
    this.name = "AdminApiError";
  }
}

function adminHeaders(key?: string): HeadersInit {
  const adminKey = key ?? getAdminKey();
  if (!adminKey) {
    throw new AdminApiError(401, "Not signed in");
  }
  return {
    "Content-Type": "application/json",
    "X-Admin-Key": adminKey,
  };
}

async function parseError(res: Response): Promise<string> {
  try {
    const body = await res.json();
    return body.detail ?? res.statusText;
  } catch {
    return res.statusText;
  }
}

export async function verifyAdminKey(
  key: string,
): Promise<{ ok: true } | { ok: false; error: string }> {
  const res = await fetch(apiUrl("/admin/verify"), {
    method: "POST",
    headers: adminHeaders(key),
  });
  if (res.ok) return { ok: true };
  if (res.status === 503) {
    return {
      ok: false,
      error:
        "Admin key is not configured on the server yet. In Render → sportsanalyzer-api → Environment, add ADMIN_API_KEY, save, and wait for redeploy.",
    };
  }
  if (res.status === 401) {
    return { ok: false, error: "Invalid admin key." };
  }
  return {
    ok: false,
    error: `Verification failed (HTTP ${res.status}). ${await parseError(res)}`,
  };
}

export async function fetchAdminStats(): Promise<AdminStats> {
  const res = await fetch(apiUrl("/admin/stats"), {
    headers: adminHeaders(),
    cache: "no-store",
  });
  if (!res.ok) {
    throw new AdminApiError(res.status, await parseError(res));
  }
  return res.json();
}

export async function fetchUsers(): Promise<User[]> {
  const res = await fetch(apiUrl("/users"), {
    headers: adminHeaders(),
    cache: "no-store",
  });
  if (!res.ok) {
    throw new AdminApiError(res.status, await parseError(res));
  }
  return res.json();
}

export async function createUser(payload: {
  email: string;
  name: string;
  plan_type: string;
}): Promise<User> {
  const res = await fetch(apiUrl("/users"), {
    method: "POST",
    headers: adminHeaders(),
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    throw new AdminApiError(res.status, await parseError(res));
  }
  return res.json();
}

export async function pauseUser(userId: string): Promise<User> {
  const res = await fetch(apiUrl(`/users/${userId}/pause`), {
    method: "POST",
    headers: adminHeaders(),
  });
  if (!res.ok) {
    throw new AdminApiError(res.status, await parseError(res));
  }
  return res.json();
}

export async function resumeUser(userId: string): Promise<User> {
  const res = await fetch(apiUrl(`/users/${userId}/resume`), {
    method: "POST",
    headers: adminHeaders(),
  });
  if (!res.ok) {
    throw new AdminApiError(res.status, await parseError(res));
  }
  return res.json();
}

export async function revokeUser(userId: string): Promise<User> {
  const res = await fetch(apiUrl(`/users/${userId}/revoke`), {
    method: "POST",
    headers: adminHeaders(),
  });
  if (!res.ok) {
    throw new AdminApiError(res.status, await parseError(res));
  }
  return res.json();
}

export async function fetchOrganizations(): Promise<Organization[]> {
  const res = await fetch(apiUrl("/organizations"), {
    headers: adminHeaders(),
    cache: "no-store",
  });
  if (!res.ok) {
    throw new AdminApiError(res.status, await parseError(res));
  }
  return res.json();
}

export async function createOrganization(payload: {
  name: string;
  billing_email: string;
  contact_name?: string;
}): Promise<Organization> {
  const res = await fetch(apiUrl("/organizations"), {
    method: "POST",
    headers: adminHeaders(),
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    throw new AdminApiError(res.status, await parseError(res));
  }
  return res.json();
}

export async function fetchInvoices(orgId?: string): Promise<Invoice[]> {
  const qs = orgId ? `?org_id=${encodeURIComponent(orgId)}` : "";
  const res = await fetch(apiUrl(`/invoices${qs}`), {
    headers: adminHeaders(),
    cache: "no-store",
  });
  if (!res.ok) {
    throw new AdminApiError(res.status, await parseError(res));
  }
  return res.json();
}

export async function createInvoice(payload: {
  org_id: string;
  amount_cents: number;
  currency?: string;
  description?: string;
  due_at?: string | null;
}): Promise<Invoice> {
  const res = await fetch(apiUrl("/invoices"), {
    method: "POST",
    headers: adminHeaders(),
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    throw new AdminApiError(res.status, await parseError(res));
  }
  return res.json();
}

export async function sendInvoice(invoiceId: string): Promise<Invoice> {
  const res = await fetch(apiUrl(`/invoices/${invoiceId}/send`), {
    method: "POST",
    headers: adminHeaders(),
  });
  if (!res.ok) {
    throw new AdminApiError(res.status, await parseError(res));
  }
  return res.json();
}

export async function markInvoicePaid(
  invoiceId: string,
): Promise<InvoicePaidResult> {
  const res = await fetch(apiUrl(`/invoices/${invoiceId}/mark-paid`), {
    method: "POST",
    headers: adminHeaders(),
  });
  if (!res.ok) {
    throw new AdminApiError(res.status, await parseError(res));
  }
  return res.json();
}

export async function voidInvoice(invoiceId: string): Promise<Invoice> {
  const res = await fetch(apiUrl(`/invoices/${invoiceId}/void`), {
    method: "POST",
    headers: adminHeaders(),
  });
  if (!res.ok) {
    throw new AdminApiError(res.status, await parseError(res));
  }
  return res.json();
}

export async function fetchInvoiceRequests(): Promise<InvoiceRequest[]> {
  const res = await fetch(apiUrl("/invoice-requests"), {
    headers: adminHeaders(),
    cache: "no-store",
  });
  if (!res.ok) {
    throw new AdminApiError(res.status, await parseError(res));
  }
  return res.json();
}

export async function updateInvoiceRequestStatus(
  requestId: string,
  status: string,
): Promise<InvoiceRequest> {
  const res = await fetch(apiUrl(`/invoice-requests/${requestId}`), {
    method: "PATCH",
    headers: adminHeaders(),
    body: JSON.stringify({ status }),
  });
  if (!res.ok) {
    throw new AdminApiError(res.status, await parseError(res));
  }
  return res.json();
}
