"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Building2, Globe, MapPin, Plus, Search, Trash2, Users, X } from "lucide-react";
import type { Account } from "@/frontend/types";
import { formatCompactCurrency } from "@/frontend/lib/format";

export default function AccountsPage() {
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [search, setSearch] = useState("");
  const [open, setOpen] = useState(false);

  const [name, setName] = useState("");
  const [industry, setIndustry] = useState("");
  const [website, setWebsite] = useState("");
  const [city, setCity] = useState("");
  const [country, setCountry] = useState("");
  const [annualRevenue, setAnnualRevenue] = useState("10000000");
  const [employees, setEmployees] = useState("100");

  const loadAccounts = useCallback(async () => {
    const res = await fetch("/api/accounts", { cache: "no-store" });
    setAccounts((await res.json()).accounts || []);
  }, []);

  useEffect(() => {
    let active = true;
    fetch("/api/accounts", { cache: "no-store" })
      .then((r) => r.json())
      .then((d) => {
        if (active) setAccounts(d.accounts || []);
      });
    return () => {
      active = false;
    };
  }, []);

  const filtered = accounts.filter((a) => {
    if (!search.trim()) return true;
    const q = search.toLowerCase();
    return `${a.name} ${a.industry} ${a.city} ${a.country}`.toLowerCase().includes(q);
  });

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    const res = await fetch("/api/accounts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name,
        industry,
        website,
        city,
        country,
        annual_revenue: Number(annualRevenue || 0),
        employees: Number(employees || 0),
      }),
    });
    if (res.ok) {
      setOpen(false);
      setName("");
      setIndustry("");
      setWebsite("");
      setCity("");
      setCountry("");
      loadAccounts();
    }
  };

  const handleDelete = async (id: number) => {
    await fetch(`/api/accounts/${id}`, { method: "DELETE" });
    loadAccounts();
  };

  return (
    <div className="max-w-[1380px] mx-auto space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Accounts &amp; Organizations</h1>
          <p className="text-xs text-slate-500">Customer companies, firmographics, and revenue capacity.</p>
        </div>
        <div className="flex items-center gap-2.5">
          <div className="flex items-center gap-2 bg-white border border-slate-200 rounded-lg px-2.5 py-1.5 w-60">
            <Search className="w-3.5 h-3.5 text-slate-400" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search accounts..."
              className="w-full text-xs focus:outline-none"
            />
          </div>
          <button
            onClick={() => setOpen(true)}
            className="inline-flex items-center gap-1.5 bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold px-3.5 py-2 rounded-lg"
          >
            <Plus className="w-4 h-4" /> New Account
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
        {filtered.map((acc) => (
          <div
            key={acc.id}
            className="bg-white rounded-xl border border-slate-200 p-4 shadow-xs hover:shadow-md transition-shadow flex flex-col justify-between"
          >
            <div>
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-center gap-2.5">
                  <div className="h-9 w-9 rounded-lg bg-indigo-50 text-indigo-600 flex items-center justify-center shrink-0">
                    <Building2 className="w-4 h-4" />
                  </div>
                  <div>
                    <h3 className="text-sm font-bold text-slate-900">{acc.name}</h3>
                    <p className="text-xs text-slate-500">{acc.industry || "General"}</p>
                  </div>
                </div>
                <button
                  onClick={() => handleDelete(acc.id)}
                  className="p-1.5 rounded-lg text-slate-400 hover:text-rose-600 hover:bg-rose-50"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>

              <div className="mt-3 space-y-1.5 text-xs text-slate-600">
                {acc.website && (
                  <div className="flex items-center gap-1.5 text-blue-600 truncate">
                    <Globe className="w-3.5 h-3.5 shrink-0" /> {acc.website}
                  </div>
                )}
                {(acc.city || acc.country) && (
                  <div className="flex items-center gap-1.5">
                    <MapPin className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                    {[acc.city, acc.country].filter(Boolean).join(", ")}
                  </div>
                )}
              </div>
            </div>

            <div className="mt-4 pt-3 border-t border-slate-100 flex items-center justify-between text-xs">
              <div>
                <span className="text-slate-400">Annual Rev: </span>
                <span className="font-bold text-slate-800">{formatCompactCurrency(acc.annual_revenue)}</span>
              </div>
              <div className="flex items-center gap-1 text-slate-600 font-medium">
                <Users className="w-3.5 h-3.5 text-slate-400" /> {acc.employees} emp
              </div>
            </div>
          </div>
        ))}
      </div>

      {open && (
        <div className="fixed inset-0 bg-slate-900/50 backdrop-blur-xs z-50 flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl border border-slate-200 shadow-2xl w-full max-w-md">
            <div className="flex items-center justify-between px-5 py-4 border-b border-slate-200">
              <h2 className="text-base font-bold text-slate-900">New Account</h2>
              <button onClick={() => setOpen(false)} className="p-1.5 rounded-lg text-slate-400 hover:bg-slate-100">
                <X className="w-4 h-4" />
              </button>
            </div>
            <form onSubmit={handleCreate} className="p-5 space-y-3">
              <input required placeholder="Company Name *" value={name} onChange={(e) => setName(e.target.value)} className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm" />
              <div className="grid grid-cols-2 gap-3">
                <input placeholder="Industry" value={industry} onChange={(e) => setIndustry(e.target.value)} className="border border-slate-200 rounded-lg px-3 py-2 text-sm" />
                <input placeholder="Website" value={website} onChange={(e) => setWebsite(e.target.value)} className="border border-slate-200 rounded-lg px-3 py-2 text-sm" />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <input placeholder="City" value={city} onChange={(e) => setCity(e.target.value)} className="border border-slate-200 rounded-lg px-3 py-2 text-sm" />
                <input placeholder="Country" value={country} onChange={(e) => setCountry(e.target.value)} className="border border-slate-200 rounded-lg px-3 py-2 text-sm" />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <input type="number" placeholder="Annual Revenue ($)" value={annualRevenue} onChange={(e) => setAnnualRevenue(e.target.value)} className="border border-slate-200 rounded-lg px-3 py-2 text-sm" />
                <input type="number" placeholder="Employees" value={employees} onChange={(e) => setEmployees(e.target.value)} className="border border-slate-200 rounded-lg px-3 py-2 text-sm" />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button type="button" onClick={() => setOpen(false)} className="px-4 py-2 rounded-lg border border-slate-200 text-xs font-semibold">Cancel</button>
                <button type="submit" className="px-4 py-2 rounded-lg bg-blue-600 text-white text-xs font-semibold">Create Account</button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
