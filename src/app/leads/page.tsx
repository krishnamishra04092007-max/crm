"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import React, { useCallback, useEffect, useState } from "react";
import {
  ArrowRightCircle,
  CheckCircle2,
  Flame,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import type { Lead, Pipeline, PipelineStage } from "@/frontend/types";
import { formatCurrency } from "@/frontend/lib/format";
import { useRbac } from "@/frontend/providers/RbacProvider";
import { ViewControlsBar } from "@/frontend/components/crm/ViewControlsBar";
import { DetailSheet } from "@/frontend/components/crm/DetailSheet";

type PipelineWithStages = Pipeline & { stages: PipelineStage[] };

const LEAD_STATUSES = ["All", "New", "Contacted", "Qualified", "Converted", "Unqualified"] as const;

export default function LeadsPage() {
  const { session } = useRbac();
  const router = useRouter();
  const [leads, setLeads] = useState<Lead[]>([]);
  const [pipelines, setPipelines] = useState<PipelineWithStages[]>([]);
  const [statusFilter, setStatusFilter] = useState<string>("All");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);

  // Create Lead modal
  const [createOpen, setCreateOpen] = useState(false);
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [title, setTitle] = useState("");
  const [company, setCompany] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [jobTitle, setJobTitle] = useState("");
  const [source, setSource] = useState("Website");
  const [score, setScore] = useState("70");
  const [estimatedValue, setEstimatedValue] = useState("25000");
  const [notes, setNotes] = useState("");

  // Convert Lead Modal (Zoho-style Lead Conversion!)
  const [convertTarget, setConvertTarget] = useState<Lead | null>(null);
  const [convPipelineId, setConvPipelineId] = useState<number>(0);
  const [convStageId, setConvStageId] = useState<number>(0);
  const [convDealTitle, setConvDealTitle] = useState("");
  const [convValue, setConvValue] = useState("");
  const [converting, setConverting] = useState(false);

  const loadData = useCallback(async () => {
    try {
      const [lRes, pRes] = await Promise.all([
        fetch("/api/leads", { cache: "no-store" }),
        fetch("/api/pipelines", { cache: "no-store" }),
      ]);
      const lJson = await lRes.json();
      const pJson = await pRes.json();
      setLeads(lJson.leads || []);
      const pList: PipelineWithStages[] = pJson.pipelines || [];
      setPipelines(pList);
      if (pList[0]) {
        setConvPipelineId(pList[0].id);
        if (pList[0].stages[0]) setConvStageId(pList[0].stages[0].id);
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    Promise.all([
      fetch("/api/leads", { cache: "no-store" }).then((r) => r.json()),
      fetch("/api/pipelines", { cache: "no-store" }).then((r) => r.json()),
    ])
      .then(([lJson, pJson]) => {
        if (!active) return;
        setLeads(lJson.leads || []);
        const pList: PipelineWithStages[] = pJson.pipelines || [];
        setPipelines(pList);
        if (pList[0]) {
          setConvPipelineId(pList[0].id);
          if (pList[0].stages[0]) setConvStageId(pList[0].stages[0].id);
        }
        if (new URLSearchParams(window.location.search).get("new") === "1") {
          setCreateOpen(true);
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [session?.role]);

  const filteredLeads = leads.filter((l) => {
    if (statusFilter !== "All" && l.status !== statusFilter) return false;
    if (search.trim()) {
      const q = search.toLowerCase();
      const hay = `${l.title} ${l.first_name} ${l.last_name} ${l.company} ${l.email}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const handleCreateLead = async (e: React.FormEvent) => {
    e.preventDefault();
    const res = await fetch("/api/leads", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title,
        first_name: firstName,
        last_name: lastName,
        email,
        phone,
        company,
        job_title: jobTitle,
        source,
        score: Number(score || 50),
        estimated_value: Number(estimatedValue || 0),
        notes,
      }),
    });
    if (res.ok) {
      setCreateOpen(false);
      setTitle("");
      setFirstName("");
      setLastName("");
      setCompany("");
      setEmail("");
      setPhone("");
      setJobTitle("");
      setNotes("");
      loadData();
    }
  };

  const handleStatusChange = async (leadId: number, status: Lead["status"]) => {
    await fetch(`/api/leads/${leadId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status }),
    });
    loadData();
  };

  const openConvertModal = (lead: Lead) => {
    setConvertTarget(lead);
    setConvDealTitle(lead.title);
    setConvValue(String(lead.estimated_value || 0));
  };

  const handleConvert = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!convertTarget) return;
    setConverting(true);
    try {
      const res = await fetch(`/api/leads/${convertTarget.id}/convert`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          pipeline_id: convPipelineId,
          stage_id: convStageId,
          deal_title: convDealTitle,
          value: Number(convValue || 0),
        }),
      });
      if (res.ok) {
        const data = await res.json();
        setConvertTarget(null);
        router.push(`/deals/${data.deal.id}`);
      }
    } finally {
      setConverting(false);
    }
  };

  const handleDeleteLead = async (id: number) => {
    await fetch(`/api/leads/${id}`, { method: "DELETE" });
    loadData();
  };

  const selectedConvPipeline = pipelines.find((p) => p.id === convPipelineId);

  return (
    <div className="max-w-[1400px] mx-auto space-y-4">
      <ViewControlsBar
        title="Leads"
        subtitle="Inbound scoring & conversion to Deals"
        search={search}
        onSearchChange={setSearch}
        searchPlaceholder="Search leads, companies..."
        quickFilters={LEAD_STATUSES.map((st) => ({
          key: st,
          label: st,
          count: st === "All" ? leads.length : leads.filter((l) => l.status === st).length,
        }))}
        activeFilter={statusFilter}
        onFilterChange={setStatusFilter}
        onRefresh={loadData}
        primaryActionLabel="New Lead"
        onPrimaryAction={() => setCreateOpen(true)}
      />

      {/* Leads Data Grid */}
      <div className="bg-white rounded-xl border border-slate-200 shadow-xs overflow-hidden">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-400">Loading leads...</div>
        ) : filteredLeads.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-400">No leads match this filter.</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="bg-slate-50 border-b border-slate-200 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  <th className="py-3 px-4">Lead / Opportunity</th>
                  <th className="py-3 px-4">Person &amp; Company</th>
                  <th className="py-3 px-4">Score</th>
                  <th className="py-3 px-4">Est. Value</th>
                  <th className="py-3 px-4">Source</th>
                  <th className="py-3 px-4">Status</th>
                  <th className="py-3 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-sm">
                {filteredLeads.map((lead) => (
                  <tr key={lead.id} className="hover:bg-slate-50/70">
                    <td className="py-3.5 px-4">
                      <div className="font-semibold text-slate-900">{lead.title}</div>
                      <div className="text-xs text-slate-500 line-clamp-1">{lead.notes}</div>
                    </td>
                    <td className="py-3.5 px-4 text-xs">
                      <div className="font-semibold text-slate-800">
                        {lead.first_name} {lead.last_name}
                        {lead.job_title ? ` · ${lead.job_title}` : ""}
                      </div>
                      <div className="text-slate-500">
                        {lead.company || "Independent"} · {lead.email}
                      </div>
                    </td>
                    <td className="py-3.5 px-4">
                      <div className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-bold bg-indigo-50 text-indigo-700">
                        <Flame className="w-3 h-3 text-orange-500" />
                        {lead.score}
                      </div>
                    </td>
                    <td className="py-3.5 px-4 font-bold text-slate-900">
                      {formatCurrency(lead.estimated_value)}
                    </td>
                    <td className="py-3.5 px-4 text-xs text-slate-600">{lead.source}</td>
                    <td className="py-3.5 px-4">
                      {lead.status === "Converted" ? (
                        <span className="inline-flex items-center gap-1 text-xs font-semibold px-2.5 py-1 rounded-full bg-emerald-50 text-emerald-700">
                          <CheckCircle2 className="w-3.5 h-3.5" /> Converted
                        </span>
                      ) : (
                        <select
                          value={lead.status}
                          onChange={(e) => handleStatusChange(lead.id, e.target.value as Lead["status"])}
                          className="text-xs font-semibold border border-slate-200 rounded-lg px-2 py-1 bg-white text-slate-700"
                        >
                          <option value="New">New</option>
                          <option value="Contacted">Contacted</option>
                          <option value="Qualified">Qualified</option>
                          <option value="Unqualified">Unqualified</option>
                        </select>
                      )}
                    </td>
                    <td className="py-3.5 px-4 text-right">
                      <div className="inline-flex items-center gap-2">
                        {lead.status === "Converted" && lead.converted_deal_id ? (
                          <Link
                            href={`/deals/${lead.converted_deal_id}`}
                            className="inline-flex items-center gap-1 text-xs font-semibold text-blue-600 hover:underline"
                          >
                            View Deal →
                          </Link>
                        ) : (
                          <button
                            onClick={() => openConvertModal(lead)}
                            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold shadow-xs"
                          >
                            <ArrowRightCircle className="w-3.5 h-3.5" /> Convert
                          </button>
                        )}
                        <button
                          onClick={() => handleDeleteLead(lead.id)}
                          className="p-1.5 rounded-lg text-slate-400 hover:text-rose-600 hover:bg-rose-50"
                          title="Delete lead"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Create Lead Slide-Over DetailSheet (trycompai/crm style) */}
      <DetailSheet
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="Add New Lead"
        subtitle="Inbound lead intake & qualification scoring"
      >
        <form onSubmit={handleCreateLead} className="space-y-3.5">
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Lead / Opportunity Title *</label>
                <input
                  required
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="e.g., Q2 Sales Automation Rollout"
                  className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm"
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">First Name *</label>
                  <input required value={firstName} onChange={(e) => setFirstName(e.target.value)} className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm" />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Last Name</label>
                  <input value={lastName} onChange={(e) => setLastName(e.target.value)} className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm" />
                </div>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Company</label>
                  <input value={company} onChange={(e) => setCompany(e.target.value)} className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm" />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Job Title</label>
                  <input value={jobTitle} onChange={(e) => setJobTitle(e.target.value)} className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm" />
                </div>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Email</label>
                  <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm" />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Phone</label>
                  <input value={phone} onChange={(e) => setPhone(e.target.value)} className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm" />
                </div>
              </div>
              <div className="grid grid-cols-3 gap-3">
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Est. Value ($)</label>
                  <input type="number" value={estimatedValue} onChange={(e) => setEstimatedValue(e.target.value)} className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm" />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Lead Score</label>
                  <input type="number" min="0" max="100" value={score} onChange={(e) => setScore(e.target.value)} className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm" />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Source</label>
                  <select value={source} onChange={(e) => setSource(e.target.value)} className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm">
                    <option>Website</option>
                    <option>Partner Referral</option>
                    <option>Trade Show</option>
                    <option>Product Hunt</option>
                    <option>Cold Email</option>
                  </select>
                </div>
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Qualification Notes</label>
                <textarea rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm" />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button type="button" onClick={() => setCreateOpen(false)} className="px-4 py-2 rounded-lg border border-slate-200 text-xs font-semibold">Cancel</button>
                <button type="submit" className="px-4 py-2 rounded-lg bg-[#0c1712] hover:bg-emerald-800 text-white text-xs font-semibold">Create Lead</button>
              </div>
            </form>
      </DetailSheet>

      {/* Zoho-style Convert Lead Modal */}
      {convertTarget && (
        <div className="fixed inset-0 bg-slate-900/50 backdrop-blur-xs z-50 flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl border border-slate-200 shadow-2xl w-full max-w-md">
            <div className="flex items-center justify-between px-5 py-4 border-b border-slate-200">
              <div className="flex items-center gap-2">
                <Sparkles className="w-4 h-4 text-emerald-600" />
                <h2 className="text-base font-bold text-slate-900">Convert Lead to Deal</h2>
              </div>
              <button onClick={() => setConvertTarget(null)} className="p-1.5 rounded-lg text-slate-400 hover:bg-slate-100">
                <X className="w-4 h-4" />
              </button>
            </div>
            <form onSubmit={handleConvert} className="p-5 space-y-4">
              <div className="bg-emerald-50/70 border border-emerald-200 rounded-xl p-3 text-xs text-emerald-900 space-y-1">
                <div><strong>Contact:</strong> {convertTarget.first_name} {convertTarget.last_name} ({convertTarget.email || "No email"})</div>
                <div><strong>Account:</strong> {convertTarget.company || "Individual"}</div>
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Deal Title</label>
                <input required value={convDealTitle} onChange={(e) => setConvDealTitle(e.target.value)} className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm" />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Deal Value ($)</label>
                <input type="number" value={convValue} onChange={(e) => setConvValue(e.target.value)} className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm" />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Pipeline</label>
                  <select
                    value={convPipelineId}
                    onChange={(e) => {
                      const pid = Number(e.target.value);
                      setConvPipelineId(pid);
                      const p = pipelines.find((x) => x.id === pid);
                      if (p?.stages[0]) setConvStageId(p.stages[0].id);
                    }}
                    className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm"
                  >
                    {pipelines.map((p) => (
                      <option key={p.id} value={p.id}>{p.name}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Initial Stage</label>
                  <select
                    value={convStageId}
                    onChange={(e) => setConvStageId(Number(e.target.value))}
                    className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm"
                  >
                    {(selectedConvPipeline?.stages || []).map((s) => (
                      <option key={s.id} value={s.id}>{s.name}</option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button type="button" onClick={() => setConvertTarget(null)} className="px-4 py-2 rounded-lg border border-slate-200 text-xs font-semibold">Cancel</button>
                <button disabled={converting} type="submit" className="px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold">
                  {converting ? "Converting..." : "Convert & Open Deal"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
