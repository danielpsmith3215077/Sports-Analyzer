"use client";

import { useState } from "react";
import {
  createOrganization,
  type Organization,
} from "@/lib/adminApi";

export default function OrganizationsPanel({
  organizations,
  onCreated,
}: {
  organizations: Organization[];
  onCreated: (org: Organization) => void;
}) {
  const [name, setName] = useState("");
  const [billingEmail, setBillingEmail] = useState("");
  const [contactName, setContactName] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const onSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError("");
    try {
      const org = await createOrganization({
        name: name.trim(),
        billing_email: billingEmail.trim(),
        contact_name: contactName.trim() || undefined,
      });
      onCreated(org);
      setName("");
      setBillingEmail("");
      setContactName("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create organization");
    } finally {
      setLoading(false);
    }
  };

  return (
    <section className="flex flex-col gap-4 rounded-xl border border-[#2d3348] bg-[#1a1d29] p-5">
      <div>
        <h2 className="text-xl font-semibold text-zinc-50">Organizations</h2>
        <p className="mt-1 text-sm text-zinc-400">
          Create a billing organization before issuing an invoice.
        </p>
      </div>

      <form onSubmit={onSubmit} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <input
          required
          placeholder="Organization name"
          value={name}
          onChange={(e) => setName(e.target.value)}
          className="rounded-lg border border-[#2d3348] bg-[#12141c] px-3 py-2 text-sm text-zinc-100"
        />
        <input
          required
          type="email"
          placeholder="Billing email"
          value={billingEmail}
          onChange={(e) => setBillingEmail(e.target.value)}
          className="rounded-lg border border-[#2d3348] bg-[#12141c] px-3 py-2 text-sm text-zinc-100"
        />
        <input
          placeholder="Contact name"
          value={contactName}
          onChange={(e) => setContactName(e.target.value)}
          className="rounded-lg border border-[#2d3348] bg-[#12141c] px-3 py-2 text-sm text-zinc-100"
        />
        <button
          type="submit"
          disabled={loading}
          className="rounded-lg bg-[#4c8dd6] px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
        >
          {loading ? "Creating…" : "Create organization"}
        </button>
      </form>

      {error && <p className="text-sm text-red-300">{error}</p>}

      {organizations.length === 0 ? (
        <p className="text-sm text-zinc-500">No organizations yet.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[640px] text-left text-sm">
            <thead className="text-xs uppercase text-zinc-500">
              <tr>
                <th className="px-2 py-2">Name</th>
                <th className="px-2 py-2">Billing email</th>
                <th className="px-2 py-2">Contact</th>
                <th className="px-2 py-2">Status</th>
              </tr>
            </thead>
            <tbody>
              {organizations.map((org) => (
                <tr key={org.id} className="border-t border-[#2d3348]">
                  <td className="px-2 py-2 text-zinc-100">{org.name}</td>
                  <td className="px-2 py-2 text-zinc-300">{org.billing_email}</td>
                  <td className="px-2 py-2 text-zinc-400">
                    {org.contact_name || "—"}
                  </td>
                  <td className="px-2 py-2 text-zinc-400">{org.status}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
