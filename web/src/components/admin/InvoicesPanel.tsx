"use client";

import { useState } from "react";
import { dashboardUrl } from "@/lib/api";
import {
  createInvoice,
  markInvoicePaid,
  sendInvoice,
  voidInvoice,
  type Invoice,
  type Organization,
} from "@/lib/adminApi";

function formatMoney(cents: number, currency: string): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: currency || "USD",
  }).format(cents / 100);
}

export default function InvoicesPanel({
  organizations,
  invoices,
  onChanged,
}: {
  organizations: Organization[];
  invoices: Invoice[];
  onChanged: () => void;
}) {
  const [orgId, setOrgId] = useState("");
  const [amountDollars, setAmountDollars] = useState("5000");
  const [description, setDescription] = useState("Enterprise license — 6 months");
  const [dueAt, setDueAt] = useState("");
  const [loading, setLoading] = useState(false);
  const [actionId, setActionId] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [paidToken, setPaidToken] = useState<{
    invoiceNumber: string;
    token: string;
  } | null>(null);

  const onCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError("");
    setPaidToken(null);
    try {
      const dollars = Number(amountDollars);
      if (!Number.isFinite(dollars) || dollars < 0) {
        throw new Error("Enter a valid amount in dollars");
      }
      const amountCents = Math.round(dollars * 100);
      await createInvoice({
        org_id: orgId,
        amount_cents: amountCents,
        currency: "USD",
        description: description.trim() || undefined,
        due_at: dueAt ? new Date(dueAt).toISOString() : null,
      });
      setDescription("Enterprise license — 6 months");
      onChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create invoice");
    } finally {
      setLoading(false);
    }
  };

  const runAction = async (
    invoiceId: string,
    action: "send" | "paid" | "void",
  ) => {
    setActionId(invoiceId);
    setError("");
    try {
      if (action === "send") {
        await sendInvoice(invoiceId);
      } else if (action === "void") {
        await voidInvoice(invoiceId);
      } else {
        const result = await markInvoicePaid(invoiceId);
        setPaidToken({
          invoiceNumber: result.invoice.invoice_number,
          token: result.access_token,
        });
      }
      onChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Action failed");
    } finally {
      setActionId(null);
    }
  };

  const orgName = (id: string) =>
    organizations.find((o) => o.id === id)?.name || id.slice(0, 8);

  return (
    <section className="flex flex-col gap-4 rounded-xl border border-[#2d3348] bg-[#1a1d29] p-5">
      <div>
        <h2 className="text-xl font-semibold text-zinc-50">Invoices</h2>
        <p className="mt-1 text-sm text-zinc-400">
          Draft → Mark Sent → Mark Paid. Paid invoices activate an enterprise
          license and return an access token.
        </p>
      </div>

      <form
        onSubmit={onCreate}
        className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5"
      >
        <select
          required
          value={orgId}
          onChange={(e) => setOrgId(e.target.value)}
          className="rounded-lg border border-[#2d3348] bg-[#12141c] px-3 py-2 text-sm text-zinc-100"
        >
          <option value="">Select organization</option>
          {organizations.map((org) => (
            <option key={org.id} value={org.id}>
              {org.name}
            </option>
          ))}
        </select>
        <input
          required
          type="number"
          min="0"
          step="0.01"
          placeholder="Amount (USD)"
          value={amountDollars}
          onChange={(e) => setAmountDollars(e.target.value)}
          className="rounded-lg border border-[#2d3348] bg-[#12141c] px-3 py-2 text-sm text-zinc-100"
        />
        <input
          type="date"
          value={dueAt}
          onChange={(e) => setDueAt(e.target.value)}
          className="rounded-lg border border-[#2d3348] bg-[#12141c] px-3 py-2 text-sm text-zinc-100"
        />
        <input
          placeholder="Description"
          value={description}
          onChange={(e) => setDescription(e.target.value)}
          className="rounded-lg border border-[#2d3348] bg-[#12141c] px-3 py-2 text-sm text-zinc-100"
        />
        <button
          type="submit"
          disabled={loading || organizations.length === 0}
          className="rounded-lg bg-[#4c8dd6] px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
        >
          {loading ? "Creating…" : "Create invoice"}
        </button>
      </form>

      {error && <p className="text-sm text-red-300">{error}</p>}

      {paidToken && (
        <div className="rounded-lg border border-green-800 bg-green-950 px-4 py-3 text-sm text-green-200">
          <p className="font-semibold">
            {paidToken.invoiceNumber} marked paid — enterprise license active
          </p>
          <p className="mt-2 break-all font-mono text-xs text-green-100">
            Access token: {paidToken.token}
          </p>
          <a
            href={dashboardUrl(paidToken.token)}
            target="_blank"
            rel="noopener noreferrer"
            className="mt-2 inline-block text-green-300 underline"
          >
            Open dashboard with token
          </a>
        </div>
      )}

      {invoices.length === 0 ? (
        <p className="text-sm text-zinc-500">No invoices yet.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[860px] text-left text-sm">
            <thead className="text-xs uppercase text-zinc-500">
              <tr>
                <th className="px-2 py-2">Number</th>
                <th className="px-2 py-2">Organization</th>
                <th className="px-2 py-2">Amount</th>
                <th className="px-2 py-2">Status</th>
                <th className="px-2 py-2">Actions</th>
              </tr>
            </thead>
            <tbody>
              {invoices.map((inv) => (
                <tr key={inv.id} className="border-t border-[#2d3348]">
                  <td className="px-2 py-2 font-mono text-zinc-100">
                    {inv.invoice_number}
                  </td>
                  <td className="px-2 py-2 text-zinc-300">
                    {orgName(inv.org_id)}
                  </td>
                  <td className="px-2 py-2 text-zinc-200">
                    {formatMoney(inv.amount_cents, inv.currency)}
                  </td>
                  <td className="px-2 py-2 text-zinc-400">{inv.status}</td>
                  <td className="px-2 py-2">
                    <div className="flex flex-wrap gap-2">
                      {inv.status !== "paid" && inv.status !== "void" && (
                        <button
                          type="button"
                          disabled={actionId === inv.id}
                          onClick={() => runAction(inv.id, "send")}
                          className="rounded border border-[#2d3348] px-2 py-1 text-xs text-zinc-200 hover:bg-[#12141c] disabled:opacity-50"
                        >
                          Mark sent
                        </button>
                      )}
                      {inv.status !== "paid" && inv.status !== "void" && (
                        <button
                          type="button"
                          disabled={actionId === inv.id}
                          onClick={() => runAction(inv.id, "paid")}
                          className="rounded border border-green-800 px-2 py-1 text-xs text-green-300 hover:bg-green-950 disabled:opacity-50"
                        >
                          Mark paid
                        </button>
                      )}
                      {inv.status !== "paid" && inv.status !== "void" && (
                        <button
                          type="button"
                          disabled={actionId === inv.id}
                          onClick={() => runAction(inv.id, "void")}
                          className="rounded border border-red-900 px-2 py-1 text-xs text-red-300 hover:bg-red-950 disabled:opacity-50"
                        >
                          Void
                        </button>
                      )}
                      {inv.status === "paid" && (
                        <button
                          type="button"
                          disabled={actionId === inv.id}
                          onClick={() => runAction(inv.id, "paid")}
                          className="rounded border border-[#2d3348] px-2 py-1 text-xs text-zinc-300 hover:bg-[#12141c] disabled:opacity-50"
                        >
                          Show token
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
