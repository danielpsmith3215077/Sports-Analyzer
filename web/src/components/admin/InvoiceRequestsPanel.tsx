"use client";

import {
  updateInvoiceRequestStatus,
  type InvoiceRequest,
} from "@/lib/adminApi";
import { useState } from "react";

export default function InvoiceRequestsPanel({
  requests,
  onChanged,
}: {
  requests: InvoiceRequest[];
  onChanged: () => void;
}) {
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState("");

  const setStatus = async (id: string, status: string) => {
    setBusyId(id);
    setError("");
    try {
      await updateInvoiceRequestStatus(id, status);
      onChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Update failed");
    } finally {
      setBusyId(null);
    }
  };

  return (
    <section className="flex flex-col gap-4 rounded-xl border border-[#2d3348] bg-[#1a1d29] p-5">
      <div>
        <h2 className="text-xl font-semibold text-zinc-50">
          Enterprise access requests
        </h2>
        <p className="mt-1 text-sm text-zinc-400">
          Leads from the marketing form. Create an organization + invoice from
          these details.
        </p>
      </div>

      {error && <p className="text-sm text-red-300">{error}</p>}

      {requests.length === 0 ? (
        <p className="text-sm text-zinc-500">No open requests.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[760px] text-left text-sm">
            <thead className="text-xs uppercase text-zinc-500">
              <tr>
                <th className="px-2 py-2">Organization</th>
                <th className="px-2 py-2">Contact</th>
                <th className="px-2 py-2">Email</th>
                <th className="px-2 py-2">Status</th>
                <th className="px-2 py-2">Actions</th>
              </tr>
            </thead>
            <tbody>
              {requests.map((req) => (
                <tr key={req.id} className="border-t border-[#2d3348] align-top">
                  <td className="px-2 py-2 text-zinc-100">
                    <div>{req.org_name}</div>
                    {req.message && (
                      <p className="mt-1 max-w-xs text-xs text-zinc-500">
                        {req.message}
                      </p>
                    )}
                  </td>
                  <td className="px-2 py-2 text-zinc-400">
                    {req.contact_name || "—"}
                  </td>
                  <td className="px-2 py-2 text-zinc-300">{req.billing_email}</td>
                  <td className="px-2 py-2 text-zinc-400">{req.status}</td>
                  <td className="px-2 py-2">
                    <div className="flex flex-wrap gap-2">
                      {(["contacted", "invoiced", "closed"] as const).map(
                        (status) => (
                          <button
                            key={status}
                            type="button"
                            disabled={busyId === req.id || req.status === status}
                            onClick={() => setStatus(req.id, status)}
                            className="rounded border border-[#2d3348] px-2 py-1 text-xs capitalize text-zinc-300 hover:bg-[#12141c] disabled:opacity-40"
                          >
                            {status}
                          </button>
                        ),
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
