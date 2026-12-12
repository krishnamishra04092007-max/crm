"use client";

import Link from "next/link";
import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Circle, Plus, Trash2, X } from "lucide-react";
import type { Activity, Deal } from "@/frontend/types";
import { formatDateShort } from "@/frontend/lib/format";

const TYPES = ["All", "Task", "Call", "Meeting", "Email", "Note"] as const;

export default function ActivitiesPage() {
  const [activities, setActivities] = useState<Activity[]>([]);
  const [deals, setDeals] = useState<Deal[]>([]);
  const [typeFilter, setTypeFilter] = useState<string>("All");
  const [onlyOpen, setOnlyOpen] = useState(false);
  const [openModal, setOpenModal] = useState(false);

  const [type, setType] = useState<Activity["type"]>("Task");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [dueAt, setDueAt] = useState("");
  const [priority, setPriority] = useState<"Low" | "Medium" | "High">("Medium");
  const [dealId, setDealId] = useState("");

  const loadData = useCallback(async () => {
    const [aRes, dRes] = await Promise.all([
      fetch("/api/activities", { cache: "no-store" }),
      fetch("/api/deals", { cache: "no-store" }),
    ]);
    setActivities((await aRes.json()).activities || []);
    setDeals((await dRes.json()).deals || []);
  }, []);

  useEffect(() => {
    let active = true;
    Promise.all([
      fetch("/api/activities", { cache: "no-store" }).then((r) => r.json()),
      fetch("/api/deals", { cache: "no-store" }).then((r) => r.json()),
    ]).then(([aJson, dJson]) => {
      if (!active) return;
      setActivities(aJson.activities || []);
      setDeals(dJson.deals || []);
      if (new URLSearchParams(window.location.search).get("new") === "1") {
        setOpenModal(true);
      }
    });
    return () => {
      active = false;
    };
  }, []);

  const filtered = activities.filter((a) => {
    if (typeFilter !== "All" && a.type !== typeFilter) return false;
    if (onlyOpen && a.is_done === 1) return false;
    return true;
  });

  const toggleDone = async (act: Activity) => {
    await fetch(`/api/activities/${act.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ is_done: act.is_done ? 0 : 1 }),
    });
    loadData();
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    const res = await fetch("/api/activities", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        type,
        title,
        description,
        due_at: dueAt || null,
        priority,
        deal_id: dealId ? Number(dealId) : null,
      }),
    });
    if (res.ok) {
      setOpenModal(false);
      setTitle("");
      setDescription("");
      setDueAt("");
      loadData();
    }
  };

  const handleDelete = async (id: number) => {
    await fetch(`/api/activities/${id}`, { method: "DELETE" });
    loadData();
  };

  return (
    <div className="max-w-[1300px] mx-auto space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Activities &amp; Follow-Ups</h1>
          <p className="text-xs text-slate-500">Tasks, calls, meetings, and pipeline touchpoints across the team.</p>
        </div>
        <button
          onClick={() => setOpenModal(true)}
          className="inline-flex items-center gap-1.5 bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold px-3.5 py-2 rounded-lg"
        >
          <Plus className="w-4 h-4" /> Log Activity
        </button>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1.5 bg-white p-1.5 rounded-xl border border-slate-200">
          {TYPES.map((t) => (
            <button
              key={t}
              onClick={() => setTypeFilter(t)}
              className={`px-3 py-1.5 rounded-lg text-xs font-semibold ${
                typeFilter === t ? "bg-slate-900 text-white" : "text-slate-600 hover:bg-slate-100"
              }`}
            >
              {t}
            </button>
          ))}
        </div>

        <label className="inline-flex items-center gap-2 text-xs font-semibold text-slate-700 bg-white border border-slate-200 px-3 py-2 rounded-lg cursor-pointer">
          <input
            type="checkbox"
            checked={onlyOpen}
            onChange={(e) => setOnlyOpen(e.target.checked)}
            className="rounded border-slate-300"
          />
          Show Open Only
        </label>
      </div>

      <div className="bg-white rounded-xl border border-slate-200 divide-y divide-slate-100 shadow-xs">
        {filtered.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-400">No activities match your filter.</div>
        ) : (
          filtered.map((act) => (
            <div key={act.id} className="p-4 flex items-start justify-between gap-4 hover:bg-slate-50/60">
              <div className="flex items-start gap-3">
                <button
                  onClick={() => toggleDone(act)}
                  className="mt-0.5 text-slate-400 hover:text-emerald-600"
                >
                  {act.is_done ? (
                    <CheckCircle2 className="w-5 h-5 text-emerald-600" />
                  ) : (
                    <Circle className="w-5 h-5" />
                  )}
                </button>
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded bg-slate-100 text-slate-700">
                      {act.type}
                    </span>
                    <span
                      className={`text-sm font-semibold ${
                        act.is_done ? "line-through text-slate-400" : "text-slate-900"
                      }`}
                    >
                      {act.title}
                    </span>
                    <span
                      className={`text-[10px] font-semibold px-2 py-0.5 rounded-full ${
                        act.priority === "High"
                          ? "bg-rose-50 text-rose-700"
                          : act.priority === "Medium"
                          ? "bg-amber-50 text-amber-700"
                          : "bg-slate-100 text-slate-600"
                      }`}
                    >
                      {act.priority}
                    </span>
                  </div>
                  {act.description && <p className="text-xs text-slate-600 mt-1">{act.description}</p>}
                  <div className="text-[11px] text-slate-400 mt-1.5 flex flex-wrap gap-2">
                    <span>Owner: {act.owner_name}</span>
                    {act.deal_title && (
                      <Link href={`/deals/${act.deal_id}`} className="text-blue-600 hover:underline font-medium">
                        Deal: {act.deal_title}
                      </Link>
                    )}
                    {act.due_at && <span>Due: {act.due_at}</span>}
                    <span>Created: {formatDateShort(act.created_at)}</span>
                  </div>
                </div>
              </div>
              <button
                onClick={() => handleDelete(act.id)}
                className="p-1.5 rounded-lg text-slate-400 hover:text-rose-600 hover:bg-rose-50"
              >
                <Trash2 className="w-3.5 h-3.5" />
              </button>
            </div>
          ))
        )}
      </div>

      {openModal && (
        <div className="fixed inset-0 bg-slate-900/50 backdrop-blur-xs z-50 flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl border border-slate-200 shadow-2xl w-full max-w-md">
            <div className="flex items-center justify-between px-5 py-4 border-b border-slate-200">
              <h2 className="text-base font-bold text-slate-900">Log Activity</h2>
              <button onClick={() => setOpenModal(false)} className="p-1.5 rounded-lg text-slate-400 hover:bg-slate-100">
                <X className="w-4 h-4" />
              </button>
            </div>
            <form onSubmit={handleCreate} className="p-5 space-y-3">
              <div className="grid grid-cols-2 gap-3">
                <select value={type} onChange={(e) => setType(e.target.value as Activity["type"])} className="border border-slate-200 rounded-lg px-3 py-2 text-sm">
                  <option value="Task">Task</option>
                  <option value="Call">Call</option>
                  <option value="Meeting">Meeting</option>
                  <option value="Email">Email</option>
                  <option value="Note">Note</option>
                </select>
                <select value={priority} onChange={(e) => setPriority(e.target.value as "Low" | "Medium" | "High")} className="border border-slate-200 rounded-lg px-3 py-2 text-sm">
                  <option value="High">High Priority</option>
                  <option value="Medium">Medium Priority</option>
                  <option value="Low">Low Priority</option>
                </select>
              </div>
              <input required placeholder="Title / Summary *" value={title} onChange={(e) => setTitle(e.target.value)} className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm" />
              <select value={dealId} onChange={(e) => setDealId(e.target.value)} className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm">
                <option value="">Link to Deal (optional)...</option>
                {deals.map((d) => (
                  <option key={d.id} value={d.id}>{d.title}</option>
                ))}
              </select>
              <input type="date" value={dueAt} onChange={(e) => setDueAt(e.target.value)} className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm" />
              <textarea rows={2} placeholder="Notes / Next steps" value={description} onChange={(e) => setDescription(e.target.value)} className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm" />
              <div className="flex justify-end gap-2 pt-2">
                <button type="button" onClick={() => setOpenModal(false)} className="px-4 py-2 rounded-lg border border-slate-200 text-xs font-semibold">Cancel</button>
                <button type="submit" className="px-4 py-2 rounded-lg bg-blue-600 text-white text-xs font-semibold">Save Activity</button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
