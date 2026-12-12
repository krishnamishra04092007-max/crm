"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Building2, Mail, MapPin, Phone, Plus, Search, Trash2, X } from "lucide-react";
import type { Account, Contact } from "@/frontend/types";
import { getInitials } from "@/frontend/lib/format";
import { useRbac } from "@/frontend/providers/RbacProvider";

export default function ContactsPage() {
  const { session } = useRbac();
  const [contacts, setContacts] = useState<Contact[]>([]);
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [open, setOpen] = useState(false);

  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [jobTitle, setJobTitle] = useState("");
  const [accountId, setAccountId] = useState("");
  const [city, setCity] = useState("");
  const [leadSource, setLeadSource] = useState("Inbound Demo");

  const loadData = useCallback(async () => {
    try {
      const [cRes, aRes] = await Promise.all([
        fetch("/api/contacts", { cache: "no-store" }),
        fetch("/api/accounts", { cache: "no-store" }),
      ]);
      setContacts((await cRes.json()).contacts || []);
      setAccounts((await aRes.json()).accounts || []);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    Promise.all([
      fetch("/api/contacts", { cache: "no-store" }).then((r) => r.json()),
      fetch("/api/accounts", { cache: "no-store" }).then((r) => r.json()),
    ])
      .then(([cJson, aJson]) => {
        if (!active) return;
        setContacts(cJson.contacts || []);
        setAccounts(aJson.accounts || []);
        if (new URLSearchParams(window.location.search).get("new") === "1") {
          setOpen(true);
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [session?.role]);

  const filtered = contacts.filter((c) => {
    if (!search.trim()) return true;
    const q = search.toLowerCase();
    return `${c.first_name} ${c.last_name} ${c.email} ${c.account_name || ""} ${c.job_title}`
      .toLowerCase()
      .includes(q);
  });

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    const res = await fetch("/api/contacts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        first_name: firstName,
        last_name: lastName,
        email,
        phone,
        job_title: jobTitle,
        account_id: accountId ? Number(accountId) : null,
        city,
        lead_source: leadSource,
      }),
    });
    if (res.ok) {
      setOpen(false);
      setFirstName("");
      setLastName("");
      setEmail("");
      setPhone("");
      setJobTitle("");
      setCity("");
      loadData();
    }
  };

  const handleDelete = async (id: number) => {
    await fetch(`/api/contacts/${id}`, { method: "DELETE" });
    loadData();
  };

  return (
    <div className="max-w-[1380px] mx-auto space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Contacts</h1>
          <p className="text-xs text-slate-500">Decision-makers and stakeholders linked to deals and accounts.</p>
        </div>
        <div className="flex items-center gap-2.5">
          <div className="flex items-center gap-2 bg-white border border-slate-200 rounded-lg px-2.5 py-1.5 w-60">
            <Search className="w-3.5 h-3.5 text-slate-400" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search contacts..."
              className="w-full text-xs focus:outline-none"
            />
          </div>
          <button
            onClick={() => setOpen(true)}
            className="inline-flex items-center gap-1.5 bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold px-3.5 py-2 rounded-lg"
          >
            <Plus className="w-4 h-4" /> New Contact
          </button>
        </div>
      </div>

      <div className="bg-white rounded-xl border border-slate-200 shadow-xs overflow-hidden">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-400">Loading contacts...</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="bg-slate-50 border-b border-slate-200 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  <th className="py-3 px-4">Contact</th>
                  <th className="py-3 px-4">Account &amp; Role</th>
                  <th className="py-3 px-4">Email &amp; Phone</th>
                  <th className="py-3 px-4">Location</th>
                  <th className="py-3 px-4">Source</th>
                  <th className="py-3 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-sm">
                {filtered.map((c) => (
                  <tr key={c.id} className="hover:bg-slate-50/70">
                    <td className="py-3 px-4">
                      <div className="flex items-center gap-2.5">
                        <div className="h-8 w-8 rounded-full bg-blue-50 text-blue-700 text-xs font-bold flex items-center justify-center">
                          {getInitials(`${c.first_name} ${c.last_name}`)}
                        </div>
                        <div className="font-semibold text-slate-900">
                          {c.first_name} {c.last_name}
                        </div>
                      </div>
                    </td>
                    <td className="py-3 px-4 text-xs">
                      <div className="font-semibold text-slate-800 flex items-center gap-1">
                        <Building2 className="w-3.5 h-3.5 text-slate-400" />
                        {c.account_name || "Independent"}
                      </div>
                      <div className="text-slate-500">{c.job_title || "—"}</div>
                    </td>
                    <td className="py-3 px-4 text-xs space-y-0.5">
                      <div className="text-blue-600 flex items-center gap-1">
                        <Mail className="w-3 h-3" /> {c.email || "—"}
                      </div>
                      <div className="text-slate-600 flex items-center gap-1">
                        <Phone className="w-3 h-3" /> {c.phone || "—"}
                      </div>
                    </td>
                    <td className="py-3 px-4 text-xs text-slate-600">
                      <span className="inline-flex items-center gap-1">
                        <MapPin className="w-3 h-3 text-slate-400" /> {c.city || "—"}
                      </span>
                    </td>
                    <td className="py-3 px-4 text-xs">
                      <span className="px-2 py-0.5 rounded-full bg-slate-100 text-slate-700 font-medium">
                        {c.lead_source}
                      </span>
                    </td>
                    <td className="py-3 px-4 text-right">
                      <button
                        onClick={() => handleDelete(c.id)}
                        className="p-1.5 rounded-lg text-slate-400 hover:text-rose-600 hover:bg-rose-50"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {open && (
        <div className="fixed inset-0 bg-slate-900/50 backdrop-blur-xs z-50 flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl border border-slate-200 shadow-2xl w-full max-w-md">
            <div className="flex items-center justify-between px-5 py-4 border-b border-slate-200">
              <h2 className="text-base font-bold text-slate-900">New Contact</h2>
              <button onClick={() => setOpen(false)} className="p-1.5 rounded-lg text-slate-400 hover:bg-slate-100">
                <X className="w-4 h-4" />
              </button>
            </div>
            <form onSubmit={handleCreate} className="p-5 space-y-3">
              <div className="grid grid-cols-2 gap-3">
                <input required placeholder="First Name *" value={firstName} onChange={(e) => setFirstName(e.target.value)} className="border border-slate-200 rounded-lg px-3 py-2 text-sm" />
                <input placeholder="Last Name" value={lastName} onChange={(e) => setLastName(e.target.value)} className="border border-slate-200 rounded-lg px-3 py-2 text-sm" />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <input type="email" placeholder="Email" value={email} onChange={(e) => setEmail(e.target.value)} className="border border-slate-200 rounded-lg px-3 py-2 text-sm" />
                <input placeholder="Phone" value={phone} onChange={(e) => setPhone(e.target.value)} className="border border-slate-200 rounded-lg px-3 py-2 text-sm" />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <input placeholder="Job Title" value={jobTitle} onChange={(e) => setJobTitle(e.target.value)} className="border border-slate-200 rounded-lg px-3 py-2 text-sm" />
                <select value={accountId} onChange={(e) => setAccountId(e.target.value)} className="border border-slate-200 rounded-lg px-3 py-2 text-sm">
                  <option value="">Account...</option>
                  {accounts.map((a) => (
                    <option key={a.id} value={a.id}>{a.name}</option>
                  ))}
                </select>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <input placeholder="City" value={city} onChange={(e) => setCity(e.target.value)} className="border border-slate-200 rounded-lg px-3 py-2 text-sm" />
                <select value={leadSource} onChange={(e) => setLeadSource(e.target.value)} className="border border-slate-200 rounded-lg px-3 py-2 text-sm">
                  <option>Inbound Demo</option>
                  <option>Website</option>
                  <option>Partner Referral</option>
                  <option>LinkedIn</option>
                </select>
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button type="button" onClick={() => setOpen(false)} className="px-4 py-2 rounded-lg border border-slate-200 text-xs font-semibold">Cancel</button>
                <button type="submit" className="px-4 py-2 rounded-lg bg-blue-600 text-white text-xs font-semibold">Save Contact</button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
