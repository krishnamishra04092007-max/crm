"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import React, { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  Building2,
  Calendar,
  CheckCircle2,
  Circle,
  FileText,
  Mail,
  MessageSquare,
  Phone,
  Plus,
  Trash2,
  User,
  Users,
} from "lucide-react";
import type { Activity, CustomAttribute, Deal, Pipeline, PipelineStage, Quote } from "@/frontend/types";
import { formatCurrency, formatDateShort, getDaysInStage, isDealRotting } from "@/frontend/lib/format";
import { useRbac } from "@/frontend/providers/RbacProvider";

type PipelineWithStages = Pipeline & { stages: PipelineStage[] };

export default function DealDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const { session } = useRbac();
  const dealId = Number(params.id);

  const [deal, setDeal] = useState<Deal | null>(null);
  const [activities, setActivities] = useState<Activity[]>([]);
  const [quotes, setQuotes] = useState<Quote[]>([]);
  const [pipelines, setPipelines] = useState<PipelineWithStages[]>([]);
  const [attributes, setAttributes] = useState<CustomAttribute[]>([]);
  const [loading, setLoading] = useState(true);

  // Activity composer
  const [actType, setActType] = useState<Activity["type"]>("Note");
  const [actTitle, setActTitle] = useState("");
  const [actDesc, setActDesc] = useState("");
  const [actDue, setActDue] = useState("");
  const [actPriority, setActPriority] = useState<"Low" | "Medium" | "High">("Medium");
  const [submittingAct, setSubmittingAct] = useState(false);

  // Quick edit value
  const [editingValue, setEditingValue] = useState(false);
  const [draftValue, setDraftValue] = useState("");

  const loadDeal = useCallback(async () => {
    try {
      const [dRes, pRes, aRes] = await Promise.all([
        fetch(`/api/deals/${dealId}`, { cache: "no-store" }),
        fetch("/api/pipelines", { cache: "no-store" }),
        fetch("/api/attributes?entityType=deal", { cache: "no-store" }),
      ]);
      if (!dRes.ok) {
        setDeal(null);
        return;
      }
      const dJson = await dRes.json();
      const pJson = pRes.ok ? await pRes.json() : { pipelines: [] };
      const aJson = aRes.ok ? await aRes.json() : { attributes: [] };
      setDeal(dJson.deal);
      setDraftValue(String(dJson.deal?.value ?? 0));
      setActivities(dJson.activities || []);
      setQuotes(dJson.quotes || []);
      setPipelines(pJson.pipelines || []);
      setAttributes(aJson.attributes || []);
    } finally {
      setLoading(false);
    }
  }, [dealId]);

  useEffect(() => {
    if (dealId && session) loadDeal();
  }, [dealId, session, session?.role, loadDeal]);

  const activePipeline = pipelines.find((p) => p.id === deal?.pipeline_id);

  const handleStageClick = async (stage: PipelineStage) => {
    if (!deal || deal.stage_id === stage.id) return;
    await fetch(`/api/deals/${deal.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ stage_id: stage.id }),
    });
    loadDeal();
  };

  const handleSaveValue = async () => {
    if (!deal) return;
    await fetch(`/api/deals/${deal.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ value: Number(draftValue || 0) }),
    });
    setEditingValue(false);
    loadDeal();
  };

  const handleAddActivity = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!deal || !actTitle.trim()) return;
    setSubmittingAct(true);
    try {
      await fetch("/api/activities", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          type: actType,
          title: actTitle.trim(),
          description: actDesc.trim(),
          due_at: actDue || null,
          priority: actPriority,
          deal_id: deal.id,
          contact_id: deal.contact_id,
          account_id: deal.account_id,
          owner_name: deal.owner_name,
        }),
      });
      setActTitle("");
      setActDesc("");
      setActDue("");
      await loadDeal();
    } finally {
      setSubmittingAct(false);
    }
  };

  const toggleActivity = async (act: Activity) => {
    await fetch(`/api/activities/${act.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ is_done: act.is_done ? 0 : 1 }),
    });
    loadDeal();
  };

  const handleDeleteDeal = async () => {
    if (!deal) return;
    await fetch(`/api/deals/${deal.id}`, { method: "DELETE" });
    router.push("/deals");
  };

  if (loading) {
    return <div className="p-6 text-sm text-slate-500">Loading 360° deal view...</div>;
  }

  if (!deal) {
    return (
      <div className="p-8 text-center">
        <p className="text-slate-600 mb-3">Deal not found.</p>
        <Link href="/deals" className="text-blue-600 font-semibold text-sm hover:underline">
          Back to Deals Pipeline
        </Link>
      </div>
    );
  }

  const customVals: Record<string, string> = (() => {
    try {
      return JSON.parse(deal.custom_fields || "{}");
    } catch {
      return {};
    }
  })();

  const rotting = isDealRotting(deal);
  const daysInStage = getDaysInStage(deal.stage_entered_at);

  return (
    <div className="max-w-[1380px] mx-auto space-y-5">
      {/* Top Breadcrumb & Actions */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Link
            href="/deals"
            className="p-2 rounded-lg bg-white border border-slate-200 text-slate-600 hover:bg-slate-50"
          >
            <ArrowLeft className="w-4 h-4" />
          </Link>
          <div>
            <div className="flex items-center gap-2.5">
              <h1 className="text-xl font-bold text-slate-900">{deal.title}</h1>
              {rotting && (
                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-amber-50 border border-amber-200 text-amber-700 text-xs font-semibold">
                  <AlertTriangle className="w-3.5 h-3.5" /> Rotting ({daysInStage}d in stage)
                </span>
              )}
            </div>
            <p className="text-xs text-slate-500">
              {activePipeline?.name} · Owner: {deal.owner_name} · Created {formatDateShort(deal.created_at)}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {session?.role !== "intern" && (
            <Link
              href={`/quotes?dealId=${deal.id}`}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-white border border-slate-200 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              <FileText className="w-3.5 h-3.5 text-blue-600" /> Quotes ({quotes.length})
            </Link>
          )}
          <button
            onClick={handleDeleteDeal}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-white border border-rose-200 text-xs font-semibold text-rose-600 hover:bg-rose-50"
          >
            <Trash2 className="w-3.5 h-3.5" /> Delete
          </button>
        </div>
      </div>

      {/* Zoho-style Interactive Stage Progress Bar */}
      {activePipeline && (
        <div className="bg-white rounded-xl border border-slate-200 p-3 shadow-xs">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 mb-2 px-1">
            Pipeline Stage Progression (Click to transition)
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-6 gap-2">
            {activePipeline.stages.map((st) => {
              const isCurrent = st.id === deal.stage_id;
              return (
                <button
                  key={st.id}
                  onClick={() => handleStageClick(st)}
                  className={`px-3 py-2 rounded-lg border text-left transition-all ${
                    isCurrent
                      ? "border-transparent text-white shadow-sm"
                      : "bg-slate-50 hover:bg-slate-100 border-slate-200 text-slate-700"
                  }`}
                  style={isCurrent ? { backgroundColor: st.color } : undefined}
                >
                  <div className="text-xs font-bold truncate">{st.name}</div>
                  <div className={`text-[10px] ${isCurrent ? "text-white/85" : "text-slate-400"}`}>
                    {st.probability}% prob
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      )}

      {/* 360 Split: Left Inspector + Right Timeline */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        {/* Left Details Panel */}
        <div className="lg:col-span-4 space-y-4">
          <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-xs space-y-3.5">
            <div className="flex items-center justify-between border-b border-slate-100 pb-2.5">
              <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
                Deal Summary
              </span>
              <span className="text-xs font-semibold px-2 py-0.5 rounded-full bg-blue-50 text-blue-700">
                {deal.probability}% Probability
              </span>
            </div>

            <div>
              <div className="text-xs text-slate-500">Deal Value</div>
              {editingValue ? (
                <div className="flex items-center gap-2 mt-1">
                  <input
                    type="number"
                    value={draftValue}
                    onChange={(e) => setDraftValue(e.target.value)}
                    className="border border-slate-300 rounded-md px-2 py-1 text-sm w-32"
                  />
                  <button
                    onClick={handleSaveValue}
                    className="px-2.5 py-1 rounded bg-blue-600 text-white text-xs font-semibold"
                  >
                    Save
                  </button>
                </div>
              ) : (
                <div className="flex items-center gap-2">
                  <span className="text-2xl font-bold text-slate-900">{formatCurrency(deal.value)}</span>
                  <button
                    onClick={() => setEditingValue(true)}
                    className="text-xs text-blue-600 hover:underline font-medium"
                  >
                    Edit
                  </button>
                </div>
              )}
            </div>

            <div className="grid grid-cols-2 gap-3 text-xs pt-1">
              <div>
                <div className="text-slate-400">Expected Close</div>
                <div className="font-semibold text-slate-800 mt-0.5 flex items-center gap-1">
                  <Calendar className="w-3.5 h-3.5 text-slate-400" />
                  {deal.expected_close_date || "Not set"}
                </div>
              </div>
              <div>
                <div className="text-slate-400">Lead Source</div>
                <div className="font-semibold text-slate-800 mt-0.5">{deal.lead_source || "—"}</div>
              </div>
            </div>

            {deal.description && (
              <div className="pt-2 border-t border-slate-100 text-xs text-slate-600 leading-relaxed">
                {deal.description}
              </div>
            )}
          </div>

          {/* Contact & Account Card */}
          <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-xs space-y-3">
            <div className="text-xs font-bold uppercase tracking-wider text-slate-500">
              Stakeholders
            </div>
            <div className="flex items-start gap-2.5 text-sm">
              <Building2 className="w-4 h-4 text-slate-400 mt-0.5 shrink-0" />
              <div>
                <div className="font-semibold text-slate-800">{deal.account_name || "No Account"}</div>
                <div className="text-xs text-slate-400">Organization / Account</div>
              </div>
            </div>
            <div className="flex items-start gap-2.5 text-sm">
              <User className="w-4 h-4 text-slate-400 mt-0.5 shrink-0" />
              <div>
                <div className="font-semibold text-slate-800">{deal.contact_name || "No Contact"}</div>
                {deal.contact_email && <div className="text-xs text-blue-600">{deal.contact_email}</div>}
              </div>
            </div>
          </div>

          {/* Krayin Custom Attributes */}
          {attributes.length > 0 && (
            <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-xs space-y-2.5">
              <div className="text-xs font-bold uppercase tracking-wider text-slate-500">
                Custom Attributes
              </div>
              {attributes.map((attr) => (
                <div key={attr.id} className="flex items-center justify-between text-xs py-1 border-b border-slate-50 last:border-0">
                  <span className="text-slate-500">{attr.label}</span>
                  <span className="font-semibold text-slate-800">{customVals[attr.code] || "—"}</span>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Right Activity Composer & 360 Timeline */}
        <div className="lg:col-span-8 space-y-4">
          {/* Quick Activity Logger */}
          <form onSubmit={handleAddActivity} className="bg-white rounded-xl border border-slate-200 p-4 shadow-xs space-y-3">
            <div className="flex flex-wrap items-center gap-1.5">
              {(["Note", "Call", "Meeting", "Task", "Email"] as const).map((t) => (
                <button
                  key={t}
                  type="button"
                  onClick={() => setActType(t)}
                  className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors ${
                    actType === t
                      ? "bg-slate-900 text-white"
                      : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                  }`}
                >
                  {t}
                </button>
              ))}
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
              <input
                required
                value={actTitle}
                onChange={(e) => setActTitle(e.target.value)}
                placeholder={`Log a ${actType.toLowerCase()} summary...`}
                className="sm:col-span-2 border border-slate-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500/30"
              />
              <select
                value={actPriority}
                onChange={(e) => setActPriority(e.target.value as "Low" | "Medium" | "High")}
                className="border border-slate-200 rounded-lg px-3 py-2 text-sm"
              >
                <option value="High">High Priority</option>
                <option value="Medium">Medium Priority</option>
                <option value="Low">Low Priority</option>
              </select>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
              <input
                value={actDesc}
                onChange={(e) => setActDesc(e.target.value)}
                placeholder="Additional details or next steps..."
                className="sm:col-span-2 border border-slate-200 rounded-lg px-3 py-2 text-xs"
              />
              <input
                type="date"
                value={actDue}
                onChange={(e) => setActDue(e.target.value)}
                className="border border-slate-200 rounded-lg px-3 py-2 text-xs"
              />
            </div>

            <div className="flex justify-end">
              <button
                disabled={submittingAct}
                type="submit"
                className="inline-flex items-center gap-1.5 bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold px-4 py-2 rounded-lg"
              >
                <Plus className="w-3.5 h-3.5" /> Add {actType}
              </button>
            </div>
          </form>

          {/* Chronological Timeline */}
          <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-xs">
            <h2 className="text-sm font-bold text-slate-900 mb-3">
              360° Activity Timeline ({activities.length})
            </h2>
            {activities.length === 0 ? (
              <p className="text-xs text-slate-400 py-6 text-center">No activities recorded yet.</p>
            ) : (
              <div className="space-y-3">
                {activities.map((act) => {
                  const Icon =
                    act.type === "Call"
                      ? Phone
                      : act.type === "Meeting"
                      ? Users
                      : act.type === "Email"
                      ? Mail
                      : MessageSquare;
                  return (
                    <div
                      key={act.id}
                      className="flex items-start gap-3 p-3 rounded-xl border border-slate-100 bg-slate-50/50"
                    >
                      <button
                        onClick={() => toggleActivity(act)}
                        className="mt-0.5 text-slate-400 hover:text-emerald-600"
                        title="Toggle completion"
                      >
                        {act.is_done ? (
                          <CheckCircle2 className="w-4 h-4 text-emerald-600" />
                        ) : (
                          <Circle className="w-4 h-4" />
                        )}
                      </button>
                      <div className="flex-1 min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="inline-flex items-center gap-1 text-[10px] font-bold uppercase px-2 py-0.5 rounded bg-white border border-slate-200 text-slate-700">
                            <Icon className="w-3 h-3" /> {act.type}
                          </span>
                          <span
                            className={`text-sm font-semibold ${
                              act.is_done && act.type === "Task"
                                ? "line-through text-slate-400"
                                : "text-slate-900"
                            }`}
                          >
                            {act.title}
                          </span>
                        </div>
                        {act.description && (
                          <p className="text-xs text-slate-600 mt-1">{act.description}</p>
                        )}
                        <div className="text-[11px] text-slate-400 mt-1.5">
                          {act.owner_name} · {formatDateShort(act.created_at)}
                          {act.due_at ? ` · Due: ${act.due_at}` : ""}
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
