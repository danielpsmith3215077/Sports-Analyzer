"use client";

import { useState } from "react";
import { apiUrl } from "@/lib/api";

/**
 * Public marketing form: creates an invoice_request lead for the owner to
 * invoice. Replaces Stripe Subscribe checkout buttons.
 */
export default function InvoiceRequestForm({
  className = "",
}: {
  className?: string;
}) {
  const [orgName, setOrgName] = useState("");
  const [contactName, setContactName] = useState("");
  const [billingEmail, setBillingEmail] = useState("");
  const [message, setMessage] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitted, setSubmitted] = useState(false);

  const onSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(apiUrl("/invoice-requests"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          org_name: orgName.trim(),
          contact_name: contactName.trim() || null,
          billing_email: billingEmail.trim(),
          message: message.trim() || null,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        const detail =
          typeof data.detail === "string"
            ? data.detail
            : Array.isArray(data.detail)
              ? data.detail.map((d: { msg?: string }) => d.msg).join(", ")
              : `Request failed (HTTP ${res.status})`;
        throw new Error(detail);
      }
      setSubmitted(true);
      setOrgName("");
      setContactName("");
      setBillingEmail("");
      setMessage("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not submit request.");
    } finally {
      setLoading(false);
    }
  };

  if (submitted) {
    return (
      <div className={`sa-card flex flex-col gap-3 ${className}`}>
        <p className="sa-display text-xl text-[var(--foreground)]">
          Request received
        </p>
        <p className="text-sm leading-relaxed text-[var(--muted-strong)]">
          We&apos;ll follow up with an organization invoice and licensed access
          instructions. Prefer email? Reach us at{" "}
          <a
            href="mailto:billing@sportsanalyzer.app?subject=Enterprise%20invoice%20request"
            className="text-[var(--champagne)] underline-offset-2 hover:underline"
          >
            billing@sportsanalyzer.app
          </a>
          .
        </p>
        <button
          type="button"
          className="sa-btn sa-btn-ghost w-fit"
          onClick={() => setSubmitted(false)}
        >
          Submit another request
        </button>
      </div>
    );
  }

  return (
    <form
      onSubmit={onSubmit}
      className={`sa-card flex flex-col gap-4 ${className}`}
    >
      <div>
        <h3 className="sa-display text-2xl text-[var(--foreground)]">
          Request enterprise access
        </h3>
        <p className="mt-2 text-sm leading-relaxed text-[var(--muted)]">
          Tell us about your organization. We&apos;ll send a custom invoice —
          no self-serve card checkout.
        </p>
      </div>

      <label className="flex flex-col gap-1.5 text-sm">
        <span className="text-[var(--muted)]">Organization name</span>
        <input
          required
          value={orgName}
          onChange={(e) => setOrgName(e.target.value)}
          className="rounded-[var(--radius)] border border-[var(--border-strong)] bg-[var(--ink-deep)] px-3 py-2 text-[var(--foreground)] outline-none focus:border-[var(--champagne)]"
          maxLength={200}
        />
      </label>

      <label className="flex flex-col gap-1.5 text-sm">
        <span className="text-[var(--muted)]">Contact name</span>
        <input
          value={contactName}
          onChange={(e) => setContactName(e.target.value)}
          className="rounded-[var(--radius)] border border-[var(--border-strong)] bg-[var(--ink-deep)] px-3 py-2 text-[var(--foreground)] outline-none focus:border-[var(--champagne)]"
          maxLength={200}
        />
      </label>

      <label className="flex flex-col gap-1.5 text-sm">
        <span className="text-[var(--muted)]">Billing email</span>
        <input
          required
          type="email"
          value={billingEmail}
          onChange={(e) => setBillingEmail(e.target.value)}
          className="rounded-[var(--radius)] border border-[var(--border-strong)] bg-[var(--ink-deep)] px-3 py-2 text-[var(--foreground)] outline-none focus:border-[var(--champagne)]"
          maxLength={254}
        />
      </label>

      <label className="flex flex-col gap-1.5 text-sm">
        <span className="text-[var(--muted)]">Notes (optional)</span>
        <textarea
          value={message}
          onChange={(e) => setMessage(e.target.value)}
          rows={3}
          className="resize-y rounded-[var(--radius)] border border-[var(--border-strong)] bg-[var(--ink-deep)] px-3 py-2 text-[var(--foreground)] outline-none focus:border-[var(--champagne)]"
          maxLength={4000}
          placeholder="Seat count, timeline, or desk requirements"
        />
      </label>

      <button
        type="submit"
        disabled={loading}
        className="sa-btn sa-btn-primary w-full disabled:cursor-not-allowed disabled:opacity-60"
      >
        {loading ? "Sending…" : "Get an invoice"}
      </button>

      {error && <p className="text-xs text-[var(--danger)]">{error}</p>}

      <p className="text-xs text-[var(--muted)]">
        Or email{" "}
        <a
          href="mailto:billing@sportsanalyzer.app?subject=Enterprise%20invoice%20request"
          className="text-[var(--champagne)] underline-offset-2 hover:underline"
        >
          billing@sportsanalyzer.app
        </a>
      </p>
    </form>
  );
}
