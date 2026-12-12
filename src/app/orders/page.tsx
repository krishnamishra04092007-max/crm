"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Database, Lock, Play, ShieldAlert, ShieldCheck } from "lucide-react";
import { useRbac } from "@/frontend/providers/RbacProvider";

interface TemplateInfo {
  query_id: string;
  title: string;
  description: string;
  resource: string;
  access_by_role: Record<string, { allowed: boolean; columns: string[] }>;
}

interface SqlResult {
  allowed: boolean;
  decision: "ALLOW" | "DENY";
  audit_id: number;
  role: string;
  query_id: string;
  resource: string;
  reason: string;
  columns: string[];
  rows: Record<string, unknown>[];
  sql: string | null;
}

export default function EcommerceSqlExplorerPage() {
  const { session } = useRbac();
  const [templates, setTemplates] = useState<TemplateInfo[]>([]);
  const [selectedId, setSelectedId] = useState("monthly_revenue_trend");
  const [result, setResult] = useState<SqlResult | null>(null);
  const [running, setRunning] = useState(false);

  const runTemplate = useCallback(async (qid: string) => {
    setRunning(true);
    try {
      const res = await fetch("/api/copilot/sql", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query_id: qid, limit: 25 }),
      });
      if (res.ok) {
        setResult(await res.json());
      }
    } finally {
      setRunning(false);
    }
  }, []);

  useEffect(() => {
    if (!session) return;
    let active = true;
    fetch("/api/rbac/matrix", { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((m) => {
        if (active && m) setTemplates(m.sql_templates || []);
      });
    return () => {
      active = false;
    };
  }, [session]);

  useEffect(() => {
    if (!session) return;
    let active = true;
    fetch("/api/copilot/sql", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query_id: selectedId, limit: 25 }),
    })
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (active && data) setResult(data);
      });
    return () => {
      active = false;
    };
  }, [session?.role, selectedId, session]);

  return (
    <div className="max-w-[1300px] mx-auto space-y-5">
      <div className="bg-white rounded-2xl border border-slate-200/80 p-5 shadow-2xs">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
          <div>
            <h2 className="text-sm font-bold text-slate-900 flex items-center gap-2">
              <Database className="w-4 h-4 text-amber-500" />
              E-Commerce Structured SQL Explorer (PEP-Enforced)
            </h2>
            <p className="text-xs text-slate-500">
              Select any dataset view below. Columns and tables dynamically adapt or deny based on your active role (
              <strong className="uppercase">{session?.role ?? "intern"}</strong>).
            </p>
          </div>
          <button
            onClick={() => runTemplate(selectedId)}
            disabled={running}
            className="inline-flex items-center gap-1.5 bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold px-3.5 py-2 rounded-xl"
          >
            <Play className="w-3.5 h-3.5 text-amber-400" /> {running ? "Running..." : "Execute Query"}
          </button>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
          {templates.map((t) => {
            const roleAccess = session ? t.access_by_role[session.role] : undefined;
            const allowed = roleAccess?.allowed ?? true;
            const active = selectedId === t.query_id;
            return (
              <button
                key={t.query_id}
                onClick={() => setSelectedId(t.query_id)}
                className={`p-3 rounded-xl border text-left transition-all ${
                  active
                    ? "border-amber-400 bg-amber-50/50 ring-1 ring-amber-300"
                    : "border-slate-200 hover:border-slate-300 bg-white"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-bold text-slate-900 truncate">{t.title}</span>
                  {allowed ? (
                    <span className="text-[10px] font-semibold px-1.5 py-0.5 rounded bg-emerald-50 text-emerald-700">
                      ALLOW
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-0.5 text-[10px] font-semibold px-1.5 py-0.5 rounded bg-rose-50 text-rose-700">
                      <Lock className="w-2.5 h-2.5" /> DENY
                    </span>
                  )}
                </div>
                <p className="text-[11px] text-slate-500 mt-1 line-clamp-2">{t.description}</p>
              </button>
            );
          })}
        </div>
      </div>

      {/* Result Card */}
      {result && (
        <div className="bg-white rounded-2xl border border-slate-200/80 overflow-hidden shadow-2xs">
          <div
            className={`px-5 py-3.5 border-b flex flex-wrap items-center justify-between gap-2 ${
              result.allowed ? "bg-emerald-50/50 border-emerald-200" : "bg-rose-50 border-rose-200"
            }`}
          >
            <div className="flex items-center gap-2">
              {result.allowed ? (
                <ShieldCheck className="w-4 h-4 text-emerald-600" />
              ) : (
                <ShieldAlert className="w-4 h-4 text-rose-600" />
              )}
              <span className="text-xs font-bold text-slate-900">
                Decision: {result.decision} · Resource: {result.resource}
              </span>
            </div>
            <span className="text-[11px] font-mono text-slate-500">PEP Audit #{result.audit_id}</span>
          </div>

          <div className="p-4 space-y-3">
            <p className="text-xs text-slate-700">{result.reason}</p>
            {result.sql && (
              <pre className="bg-slate-900 text-slate-100 text-[11px] p-3 rounded-xl overflow-x-auto font-mono">
                {result.sql}
              </pre>
            )}

            {result.allowed && result.rows.length > 0 && (
              <div className="overflow-x-auto border border-slate-200 rounded-xl">
                <table className="w-full text-left text-xs border-collapse">
                  <thead>
                    <tr className="bg-slate-50 border-b border-slate-200 text-[11px] font-semibold text-slate-500">
                      {result.columns.map((c) => (
                        <th key={c} className="py-2.5 px-3 whitespace-nowrap">
                          {c}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {result.rows.map((row, idx) => (
                      <tr key={idx} className="hover:bg-slate-50/70">
                        {result.columns.map((c) => (
                          <td key={c} className="py-2 px-3 text-slate-800 whitespace-nowrap">
                            {row[c] === null || row[c] === undefined ? "—" : String(row[c])}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
