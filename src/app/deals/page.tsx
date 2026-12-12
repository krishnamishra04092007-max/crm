"use client";

import Link from "next/link";
import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  Building2,
  Calendar,
  Flame,
  Plus,
  User,
} from "lucide-react";
import type { Account, Contact, CustomAttribute, Deal, Pipeline, PipelineStage } from "@/frontend/types";
import { formatCompactCurrency, formatCurrency, getDaysInStage, getInitials, isDealRotting } from "@/frontend/lib/format";
import { useRbac } from "@/frontend/providers/RbacProvider";
import { ViewControlsBar } from "@/frontend/components/crm/ViewControlsBar";
import { DetailSheet } from "@/frontend/components/crm/DetailSheet";

type PipelineWithStages = Pipeline & { stages: PipelineStage[] };

export default function DealsPipelinePage() {
  const { session } = useRbac();
  const [pipelines, setPipelines] = useState<PipelineWithStages[]>([]);
  const [selectedPipelineId, setSelectedPipelineId] = useState<number>(0);
  const [deals, setDeals] = useState<Deal[]>([]);
  const [contacts, setContacts] = useState<Contact[]>([]);
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [attributes, setAttributes] = useState<CustomAttribute[]>([]);
  const [viewMode, setViewMode] = useState<"kanban" | "list">("kanban");
  const [search, setSearch] = useState("");
  const [ownerFilter, setOwnerFilter] = useState("All");
  const [draggedDealId, setDraggedDealId] = useState<number | null>(null);
  const [dragOverStageId, setDragOverStageId] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);

  // Create Deal modal state
  const [createOpen, setCreateOpen] = useState(false);
  const [formTitle, setFormTitle] = useState("");
  const [formValue, setFormValue] = useState("25000");
  const [formStageId, setFormStageId] = useState<number>(0);
  const [formCloseDate, setFormCloseDate] = useState("");
  const [formSource, setFormSource] = useState("Inbound Demo");
  const [formAccountId, setFormAccountId] = useState("");
  const [formContactId, setFormContactId] = useState("");
  const [formOwner, setFormOwner] = useState("Alex Morgan");
  const [formDescription, setFormDescription] = useState("");
  const [formCustom, setFormCustom] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);

  const loadAll = useCallback(async () => {
    try {
      const [pRes, dRes, cRes, aRes, attrRes] = await Promise.all([
        fetch("/api/pipelines", { cache: "no-store" }),
        fetch("/api/deals", { cache: "no-store" }),
        fetch("/api/contacts", { cache: "no-store" }),
        fetch("/api/accounts", { cache: "no-store" }),
        fetch("/api/attributes?entityType=deal", { cache: "no-store" }),
      ]);
      const pJson = await pRes.json();
      const dJson = await dRes.json();
      const cJson = await cRes.json();
      const aJson = await aRes.json();
      const attrJson = await attrRes.json();

      const loadedPipelines: PipelineWithStages[] = pJson.pipelines || [];
      setPipelines(loadedPipelines);
      setDeals(dJson.deals || []);
      setContacts(cJson.contacts || []);
      setAccounts(aJson.accounts || []);
      setAttributes(attrJson.attributes || []);

      setSelectedPipelineId((prev) => {
        if (prev && loadedPipelines.some((p) => p.id === prev)) return prev;
        return loadedPipelines[0]?.id ?? 0;
      });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    Promise.all([
      fetch("/api/pipelines", { cache: "no-store" }).then((r) => r.json()),
      fetch("/api/deals", { cache: "no-store" }).then((r) => r.json()),
      fetch("/api/contacts", { cache: "no-store" }).then((r) => r.json()),
      fetch("/api/accounts", { cache: "no-store" }).then((r) => r.json()),
      fetch("/api/attributes?entityType=deal", { cache: "no-store" }).then((r) => r.json()),
    ])
      .then(([pJson, dJson, cJson, aJson, attrJson]) => {
        if (!active) return;
        const loadedPipelines: PipelineWithStages[] = pJson.pipelines || [];
        setPipelines(loadedPipelines);
        setDeals(dJson.deals || []);
        setContacts(cJson.contacts || []);
        setAccounts(aJson.accounts || []);
        setAttributes(attrJson.attributes || []);
        setSelectedPipelineId((prev) => {
          if (prev && loadedPipelines.some((p) => p.id === prev)) return prev;
          return loadedPipelines[0]?.id ?? 0;
        });
        const sp = new URLSearchParams(window.location.search);
        if (sp.get("new") === "1") {
          setFormCloseDate(new Date(Date.now() + 30 * 86400000).toISOString().slice(0, 10));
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

  const activePipeline = useMemo(
    () => pipelines.find((p) => p.id === selectedPipelineId) ?? pipelines[0],
    [pipelines, selectedPipelineId]
  );

  const effectiveFormStageId = formStageId || activePipeline?.stages[0]?.id || 0;

  const pipelineDeals = useMemo(() => {
    return deals.filter((d) => {
      if (activePipeline && d.pipeline_id !== activePipeline.id) return false;
      if (ownerFilter !== "All" && d.owner_name !== ownerFilter) return false;
      if (search.trim()) {
        const q = search.toLowerCase();
        const hay = `${d.title} ${d.account_name || ""} ${d.contact_name || ""} ${d.owner_name}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [deals, activePipeline, ownerFilter, search]);

  const owners = useMemo(
    () => Array.from(new Set(deals.map((d) => d.owner_name).filter(Boolean))),
    [deals]
  );

  const summary = useMemo(() => {
    const open = pipelineDeals.filter((d) => !d.stage_is_won && !d.stage_is_lost);
    const total = open.reduce((s, d) => s + Number(d.value || 0), 0);
    const weighted = open.reduce((s, d) => s + (Number(d.value || 0) * Number(d.probability || 0)) / 100, 0);
    const rotting = open.filter((d) => isDealRotting(d)).length;
    return { count: pipelineDeals.length, openCount: open.length, total, weighted, rotting };
  }, [pipelineDeals]);

  const moveDealToStage = async (dealId: number, targetStage: PipelineStage) => {
    const existing = deals.find((d) => d.id === dealId);
    if (!existing || existing.stage_id === targetStage.id) return;

    // Optimistic update
    const nowIso = new Date().toISOString().slice(0, 19).replace("T", " ");
    setDeals((prev) =>
      prev.map((d) =>
        d.id === dealId
          ? {
              ...d,
              stage_id: targetStage.id,
              stage_name: targetStage.name,
              stage_color: targetStage.color,
              probability: targetStage.probability,
              stage_is_won: targetStage.is_won,
              stage_is_lost: targetStage.is_lost,
              stage_entered_at: nowIso,
            }
          : d
      )
    );

    await fetch(`/api/deals/${dealId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ stage_id: targetStage.id }),
    });
  };

  const handleCreateDeal = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!formTitle.trim() || !activePipeline) return;
    setSaving(true);
    try {
      const res = await fetch("/api/deals", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: formTitle.trim(),
          pipeline_id: activePipeline.id,
          stage_id: effectiveFormStageId,
          value: Number(formValue || 0),
          expected_close_date: formCloseDate,
          lead_source: formSource,
          account_id: formAccountId ? Number(formAccountId) : null,
          contact_id: formContactId ? Number(formContactId) : null,
          owner_name: formOwner,
          description: formDescription,
          custom_fields: formCustom,
        }),
      });
      if (res.ok) {
        setCreateOpen(false);
        setFormTitle("");
        setFormDescription("");
        setFormCustom({});
        await loadAll();
      }
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return <div className="p-6 text-sm text-slate-500">Loading pipelines...</div>;
  }

  return (
    <div className="flex flex-col h-full space-y-4">
      {/* frappe/crm × trycompai/crm ViewControls Header */}
      <ViewControlsBar
        title="Deals"
        subtitle={activePipeline?.name || "Pipeline"}
        viewMode={viewMode}
        onViewModeChange={setViewMode}
        search={search}
        onSearchChange={setSearch}
        searchPlaceholder="Filter deals, accounts..."
        quickFilters={[
          { key: "All", label: "All Owners", count: deals.filter((d) => !activePipeline || d.pipeline_id === activePipeline.id).length },
          ...owners.map((o) => ({
            key: o,
            label: o,
            count: deals.filter((d) => (!activePipeline || d.pipeline_id === activePipeline.id) && d.owner_name === o).length,
          })),
        ]}
        activeFilter={ownerFilter}
        onFilterChange={setOwnerFilter}
        onRefresh={loadAll}
        primaryActionLabel="New Deal"
        onPrimaryAction={() => {
          setFormCloseDate((prev) => prev || new Date(Date.now() + 30 * 86400000).toISOString().slice(0, 10));
          setCreateOpen(true);
        }}
        extraRight={
          <select
            value={activePipeline?.id ?? ""}
            onChange={(e) => {
              const pid = Number(e.target.value);
              setSelectedPipelineId(pid);
              const targetP = pipelines.find((p) => p.id === pid);
              if (targetP?.stages[0]) setFormStageId(targetP.stages[0].id);
            }}
            className="bg-white border border-slate-200 rounded-lg px-2.5 py-1.5 text-xs font-medium text-slate-700"
          >
            {pipelines.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        }
      />

      {/* Summary Strip */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <div className="bg-white border border-slate-200 rounded-xl px-4 py-2.5 flex items-center justify-between">
          <span className="text-xs text-slate-500 font-medium">Open Deals</span>
          <span className="text-sm font-bold text-slate-900">{summary.openCount}</span>
        </div>
        <div className="bg-white border border-slate-200 rounded-xl px-4 py-2.5 flex items-center justify-between">
          <span className="text-xs text-slate-500 font-medium">Open Pipeline</span>
          <span className="text-sm font-bold text-blue-600">{formatCurrency(summary.total)}</span>
        </div>
        <div className="bg-white border border-slate-200 rounded-xl px-4 py-2.5 flex items-center justify-between">
          <span className="text-xs text-slate-500 font-medium">Weighted Forecast</span>
          <span className="text-sm font-bold text-indigo-600">{formatCurrency(summary.weighted)}</span>
        </div>
        <div className="bg-white border border-slate-200 rounded-xl px-4 py-2.5 flex items-center justify-between">
          <span className="text-xs text-slate-500 font-medium flex items-center gap-1">
            <Flame className="w-3.5 h-3.5 text-amber-500" /> Rotting (&gt;{activePipeline?.rotting_days ?? 14}d)
          </span>
          <span className={`text-sm font-bold ${summary.rotting > 0 ? "text-amber-600" : "text-emerald-600"}`}>
            {summary.rotting}
          </span>
        </div>
      </div>

      {/* Kanban Board View */}
      {viewMode === "kanban" && activePipeline && (
        <div className="flex-1 flex gap-4 overflow-x-auto pb-3 kanban-scroll min-h-[480px]">
          {activePipeline.stages.map((stage) => {
            const stageDeals = pipelineDeals.filter((d) => d.stage_id === stage.id);
            const stageTotal = stageDeals.reduce((sum, d) => sum + Number(d.value || 0), 0);
            const isDropTarget = dragOverStageId === stage.id;

            return (
              <div
                key={stage.id}
                onDragOver={(e) => {
                  e.preventDefault();
                  setDragOverStageId(stage.id);
                }}
                onDragLeave={() => setDragOverStageId((cur) => (cur === stage.id ? null : cur))}
                onDrop={(e) => {
                  e.preventDefault();
                  setDragOverStageId(null);
                  const idStr = e.dataTransfer.getData("text/plain");
                  const idNum = Number(idStr || draggedDealId);
                  if (idNum) moveDealToStage(idNum, stage);
                  setDraggedDealId(null);
                }}
                className={`w-[305px] shrink-0 flex flex-col rounded-xl border transition-colors ${
                  isDropTarget
                    ? "bg-blue-50/70 border-blue-400"
                    : "bg-slate-100/80 border-slate-200/80"
                }`}
              >
                {/* Stage Header */}
                <div className="p-3 bg-white rounded-t-xl border-b border-slate-200">
                  <div
                    className="h-1 w-full rounded-full mb-2.5"
                    style={{ backgroundColor: stage.color }}
                  />
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-bold text-slate-900">{stage.name}</span>
                      <span className="text-[11px] font-semibold px-1.5 py-0.5 rounded-full bg-slate-100 text-slate-600">
                        {stageDeals.length}
                      </span>
                    </div>
                    <span className="text-[11px] font-medium text-slate-500">
                      {stage.probability}% prob
                    </span>
                  </div>
                  <div className="mt-1 flex items-center justify-between text-xs text-slate-500">
                    <span className="font-semibold text-slate-700">{formatCurrency(stageTotal)}</span>
                    <button
                      onClick={() => {
                        setFormStageId(stage.id);
                        setCreateOpen(true);
                      }}
                      className="text-blue-600 hover:text-blue-700 font-medium inline-flex items-center gap-0.5"
                    >
                      <Plus className="w-3 h-3" /> Add
                    </button>
                  </div>
                </div>

                {/* Stage Cards */}
                <div className="flex-1 p-2.5 space-y-2.5 overflow-y-auto kanban-scroll">
                  {stageDeals.length === 0 ? (
                    <div className="border-2 border-dashed border-slate-200 rounded-lg p-5 text-center text-xs text-slate-400">
                      Drop deal here
                    </div>
                  ) : (
                    stageDeals.map((deal) => {
                      const rotting = isDealRotting(deal);
                      const daysInStage = getDaysInStage(deal.stage_entered_at);
                      return (
                        <div
                          key={deal.id}
                          draggable
                          onDragStart={(e) => {
                            setDraggedDealId(deal.id);
                            e.dataTransfer.setData("text/plain", String(deal.id));
                          }}
                          onDragEnd={() => {
                            setDraggedDealId(null);
                            setDragOverStageId(null);
                          }}
                          className={`group bg-white rounded-xl border p-3.5 shadow-xs hover:shadow-md transition-all cursor-grab active:cursor-grabbing ${
                            rotting ? "border-amber-300 ring-1 ring-amber-200/70" : "border-slate-200"
                          }`}
                        >
                          <div className="flex items-start justify-between gap-2">
                            <Link
                              href={`/deals/${deal.id}`}
                              className="text-sm font-semibold text-slate-900 hover:text-blue-600 leading-snug line-clamp-2"
                            >
                              {deal.title}
                            </Link>
                            {rotting && (
                              <span
                                title={`Rotting: ${daysInStage} days in this stage`}
                                className="shrink-0 inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-amber-50 text-amber-700 border border-amber-200 text-[10px] font-semibold"
                              >
                                <AlertTriangle className="w-3 h-3" /> {daysInStage}d
                              </span>
                            )}
                          </div>

                          <div className="mt-2 space-y-1 text-xs text-slate-500">
                            {deal.account_name && (
                              <div className="flex items-center gap-1.5 truncate">
                                <Building2 className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                                <span className="truncate">{deal.account_name}</span>
                              </div>
                            )}
                            {deal.contact_name && (
                              <div className="flex items-center gap-1.5 truncate">
                                <User className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                                <span className="truncate">{deal.contact_name}</span>
                              </div>
                            )}
                          </div>

                          <div className="mt-3 pt-2.5 border-t border-slate-100 flex items-center justify-between">
                            <div>
                              <div className="text-sm font-bold text-slate-900">
                                {formatCompactCurrency(deal.value)}
                              </div>
                              {deal.expected_close_date && (
                                <div className="text-[11px] text-slate-400 flex items-center gap-1">
                                  <Calendar className="w-3 h-3" /> {deal.expected_close_date}
                                </div>
                              )}
                            </div>

                            <div className="flex items-center gap-2">
                              <select
                                aria-label="Move stage"
                                value={deal.stage_id}
                                onChange={(e) => {
                                  const target = activePipeline.stages.find(
                                    (s) => s.id === Number(e.target.value)
                                  );
                                  if (target) moveDealToStage(deal.id, target);
                                }}
                                className="opacity-0 group-hover:opacity-100 focus:opacity-100 transition-opacity text-[11px] bg-slate-50 border border-slate-200 rounded px-1.5 py-0.5 text-slate-600"
                              >
                                {activePipeline.stages.map((st) => (
                                  <option key={st.id} value={st.id}>
                                    → {st.name}
                                  </option>
                                ))}
                              </select>
                              <div
                                title={deal.owner_name}
                                className="h-6 w-6 rounded-full bg-indigo-50 border border-indigo-200 text-indigo-700 text-[10px] font-bold flex items-center justify-center"
                              >
                                {getInitials(deal.owner_name)}
                              </div>
                            </div>
                          </div>
                        </div>
                      );
                    })
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Zoho-style List View */}
      {viewMode === "list" && (
        <div className="bg-white rounded-xl border border-slate-200 shadow-xs overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="bg-slate-50 border-b border-slate-200 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  <th className="py-3 px-4">Deal Name</th>
                  <th className="py-3 px-4">Account / Contact</th>
                  <th className="py-3 px-4">Stage</th>
                  <th className="py-3 px-4">Value</th>
                  <th className="py-3 px-4">Prob.</th>
                  <th className="py-3 px-4">Close Date</th>
                  <th className="py-3 px-4">Owner</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-sm">
                {pipelineDeals.map((deal) => (
                  <tr key={deal.id} className="hover:bg-slate-50/70">
                    <td className="py-3 px-4 font-semibold text-slate-900">
                      <Link href={`/deals/${deal.id}`} className="hover:text-blue-600">
                        {deal.title}
                      </Link>
                      {isDealRotting(deal) && (
                        <span className="ml-2 text-[10px] font-semibold px-1.5 py-0.5 rounded bg-amber-50 text-amber-700 border border-amber-200">
                          Rotting {getDaysInStage(deal.stage_entered_at)}d
                        </span>
                      )}
                    </td>
                    <td className="py-3 px-4 text-xs text-slate-600">
                      <div className="font-medium text-slate-800">{deal.account_name || "—"}</div>
                      <div className="text-slate-400">{deal.contact_name || ""}</div>
                    </td>
                    <td className="py-3 px-4">
                      <span
                        className="inline-flex items-center gap-1.5 text-xs font-semibold px-2.5 py-1 rounded-full text-white"
                        style={{ backgroundColor: deal.stage_color || "#3b82f6" }}
                      >
                        {deal.stage_name}
                      </span>
                    </td>
                    <td className="py-3 px-4 font-bold text-slate-900">{formatCurrency(deal.value)}</td>
                    <td className="py-3 px-4 text-xs text-slate-600">{deal.probability}%</td>
                    <td className="py-3 px-4 text-xs text-slate-600">{deal.expected_close_date || "—"}</td>
                    <td className="py-3 px-4 text-xs text-slate-700">{deal.owner_name}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Create Deal Slide-Over DetailSheet (trycompai/crm style) */}
      <DetailSheet
        open={Boolean(createOpen && activePipeline)}
        onClose={() => setCreateOpen(false)}
        title="Create New Deal"
        subtitle={activePipeline ? `Pipeline: ${activePipeline.name}` : undefined}
      >
        {activePipeline && (
          <form onSubmit={handleCreateDeal} className="space-y-4">
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Deal Title *</label>
                <input
                  required
                  value={formTitle}
                  onChange={(e) => setFormTitle(e.target.value)}
                  placeholder="e.g., Enterprise 100-Seat CRM Rollout"
                  className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500/30"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Deal Value ($)</label>
                  <input
                    type="number"
                    value={formValue}
                    onChange={(e) => setFormValue(e.target.value)}
                    className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Stage</label>
                  <select
                    value={effectiveFormStageId}
                    onChange={(e) => setFormStageId(Number(e.target.value))}
                    className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm"
                  >
                    {activePipeline.stages.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.name} ({s.probability}%)
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Account</label>
                  <select
                    value={formAccountId}
                    onChange={(e) => setFormAccountId(e.target.value)}
                    className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm"
                  >
                    <option value="">Select Account...</option>
                    {accounts.map((a) => (
                      <option key={a.id} value={a.id}>
                        {a.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Primary Contact</label>
                  <select
                    value={formContactId}
                    onChange={(e) => setFormContactId(e.target.value)}
                    className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm"
                  >
                    <option value="">Select Contact...</option>
                    {contacts.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.first_name} {c.last_name}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-3 gap-3">
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Expected Close</label>
                  <input
                    type="date"
                    value={formCloseDate}
                    onChange={(e) => setFormCloseDate(e.target.value)}
                    className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Lead Source</label>
                  <select
                    value={formSource}
                    onChange={(e) => setFormSource(e.target.value)}
                    className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm"
                  >
                    <option>Inbound Demo</option>
                    <option>Website</option>
                    <option>Partner Referral</option>
                    <option>Outbound</option>
                    <option>LinkedIn</option>
                    <option>Webinar</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Deal Owner</label>
                  <select
                    value={formOwner}
                    onChange={(e) => setFormOwner(e.target.value)}
                    className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm"
                  >
                    <option>Alex Morgan</option>
                    <option>Priya Nair</option>
                    <option>Marcus Chen</option>
                  </select>
                </div>
              </div>

              {/* Dynamic Custom Attributes (Krayin EAV) */}
              {attributes.length > 0 && (
                <div className="pt-2 border-t border-slate-100">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 mb-2">
                    Custom Attributes
                  </div>
                  <div className="grid grid-cols-2 gap-3">
                    {attributes.map((attr) => {
                      const opts: string[] = JSON.parse(attr.options_json || "[]");
                      return (
                        <div key={attr.id}>
                          <label className="block text-xs font-semibold text-slate-700 mb-1">
                            {attr.label}
                          </label>
                          {attr.field_type === "select" ? (
                            <select
                              value={formCustom[attr.code] || ""}
                              onChange={(e) =>
                                setFormCustom((prev) => ({ ...prev, [attr.code]: e.target.value }))
                              }
                              className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm"
                            >
                              <option value="">Select...</option>
                              {opts.map((o) => (
                                <option key={o} value={o}>
                                  {o}
                                </option>
                              ))}
                            </select>
                          ) : (
                            <input
                              type={attr.field_type === "number" ? "number" : attr.field_type === "date" ? "date" : "text"}
                              value={formCustom[attr.code] || ""}
                              onChange={(e) =>
                                setFormCustom((prev) => ({ ...prev, [attr.code]: e.target.value }))
                              }
                              className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm"
                            />
                          )}
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Description / Notes</label>
                <textarea
                  rows={2}
                  value={formDescription}
                  onChange={(e) => setFormDescription(e.target.value)}
                  className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm"
                />
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setCreateOpen(false)}
                  className="px-4 py-2 rounded-lg border border-slate-200 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                >
                  Cancel
                </button>
                <button
                  disabled={saving}
                  type="submit"
                  className="px-4 py-2 rounded-lg bg-[#0c1712] hover:bg-emerald-800 text-xs font-semibold text-white disabled:opacity-60"
                >
                  {saving ? "Creating..." : "Create Deal"}
                </button>
              </div>
            </form>
        )}
      </DetailSheet>
    </div>
  );
}
