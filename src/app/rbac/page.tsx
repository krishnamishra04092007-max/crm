"use client";

import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Lock, RefreshCw, ShieldAlert, ShieldCheck, XCircle } from "lucide-react";
import type { AuditLogEntry, Role } from "@/frontend/types";
import { useRbac } from "@/frontend/providers/RbacProvider";

interface RoleMatrixData {
  roles: Record<
    Role,
    {
      title: string;
      summary: string;
      allowed_resources: string[];
      denied_resources: string[];
      display_id: string;
    }
  >;
  rag_doc_types_by_role: Record<Role, string[]>;
  schema_relations_by_role: Record<Role, string[]>;
  sql_templates: Array<{
    query_id: string;
    title: string;
    resource: string;
    access_by_role: Record<Role, { allowed: boolean; columns: string[] }>;
  }>;
}

export default function RbacSecurityPage() {
  const { session, allowDemoSwitch, quickSwitchRole, openSignInModal } = useRbac();
  const [matrix, setMatrix] = useState<RoleMatrixData | null>(null);
  const [logs, setLogs] = useState<AuditLogEntry[]>([]);
  const [logsDeniedReason, setLogsDeniedReason] = useState("");

  const loadAudit = useCallback(async () => {
    const res = await fetch("/api/rbac/audit-logs?limit=50", { cache: "no-store" });
    const data = await res.json();
    if (!res.ok) {
      setLogs([]);
      setLogsDeniedReason(data.reason || "Access denied to audit_logs.");
    } else {
      setLogsDeniedReason("");
      setLogs(data.logs || []);
    }
  }, []);

  useEffect(() => {
    if (!session) return;
    let active = true;
    fetch("/api/rbac/matrix", { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((m) => {
        if (active && m) setMatrix(m);
      });
    return () => {
      active = false;
    };
  }, [session]);

  useEffect(() => {
    if (!session) return;
    let active = true;
    fetch("/api/rbac/audit-logs?limit=50", { cache: "no-store" }).then(async (res) => {
      if (!active) return;
      const data = await res.json();
      if (!res.ok) {
        setLogs([]);
        setLogsDeniedReason(data.reason || "Access denied to audit_logs.");
      } else {
        setLogsDeniedReason("");
        setLogs(data.logs || []);
      }
    });
    return () => {
      active = false;
    };
  }, [session, session?.role]);

  return (
    <div className="max-w-[1340px] mx-auto space-y-5">
      {/* Role Cards & Quick Switcher */}
      <div className="bg-white rounded-2xl border border-slate-200/80 p-5 shadow-2xs space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-bold text-slate-900 flex items-center gap-2">
              <ShieldCheck className="w-4 h-4 text-amber-500" />
              RBAC Policy Decision Point (PDP) — Intern, Analyst &amp; Manager
            </h2>
            <p className="text-xs text-slate-500">
              Active Session: <strong className="uppercase">{session?.role ?? "none"}</strong> ({session?.operator_id})
            </p>
          </div>
          <div className="flex items-center gap-2">
            {allowDemoSwitch &&
              (["intern", "analyst", "manager"] as Role[]).map((r) => (
                <button
                  key={r}
                  onClick={() => quickSwitchRole(r)}
                  className={`px-3 py-1.5 rounded-xl text-xs font-semibold capitalize border transition-colors ${
                    session?.role === r
                      ? "bg-amber-400 border-amber-500 text-slate-900"
                      : "bg-white border-slate-200 text-slate-700 hover:bg-slate-50"
                  }`}
                >
                  Switch to {r}
                </button>
              ))}
            <button
              onClick={openSignInModal}
              className="px-3 py-1.5 rounded-xl text-xs font-semibold bg-slate-900 text-white"
            >
              CAPTCHA Gateway
            </button>
          </div>
        </div>

        {matrix && (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {(["intern", "analyst", "manager"] as Role[]).map((r) => {
              const info = matrix.roles[r];
              return (
                <div
                  key={r}
                  className={`p-4 rounded-xl border ${
                    session?.role === r ? "border-amber-400 bg-amber-50/30" : "border-slate-200 bg-slate-50/40"
                  }`}
                >
                  <div className="flex items-center justify-between mb-2">
                    <span className="text-xs font-bold uppercase px-2 py-0.5 rounded bg-slate-900 text-white">
                      {r}
                    </span>
                    <span className="text-[11px] font-mono text-slate-400">{info.display_id}</span>
                  </div>
                  <div className="text-xs font-bold text-slate-900 mb-1">{info.title}</div>
                  <p className="text-[11px] text-slate-600 mb-3">{info.summary}</p>
                  <div className="text-[10px] font-semibold uppercase text-slate-400 mb-1">
                    RAG Doc Scopes
                  </div>
                  <div className="flex flex-wrap gap-1">
                    {matrix.rag_doc_types_by_role[r].map((dt) => (
                      <span
                        key={dt}
                        className="text-[10px] px-1.5 py-0.5 rounded bg-white border border-slate-200 text-slate-700 font-mono"
                      >
                        {dt}
                      </span>
                    ))}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* SQL Access Matrix Table */}
      {matrix && (
        <div className="bg-white rounded-2xl border border-slate-200/80 p-5 shadow-2xs overflow-x-auto">
          <h3 className="text-sm font-bold text-slate-900 mb-3">SQL Template &amp; Column Projection Matrix</h3>
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr className="bg-slate-50 border-b border-slate-200 text-[11px] font-semibold text-slate-500">
                <th className="py-2.5 px-3">Template / Resource</th>
                <th className="py-2.5 px-3">Intern</th>
                <th className="py-2.5 px-3">Analyst</th>
                <th className="py-2.5 px-3">Manager</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {matrix.sql_templates.map((t) => (
                <tr key={t.query_id}>
                  <td className="py-2.5 px-3">
                    <div className="font-semibold text-slate-900">{t.title}</div>
                    <div className="text-[11px] font-mono text-slate-400">{t.resource}</div>
                  </td>
                  {(["intern", "analyst", "manager"] as Role[]).map((r) => {
                    const cell = t.access_by_role[r];
                    return (
                      <td key={r} className="py-2.5 px-3">
                        {cell.allowed ? (
                          <span className="inline-flex items-center gap-1 text-emerald-700 font-semibold">
                            <CheckCircle2 className="w-3.5 h-3.5" /> {cell.columns.length} cols
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1 text-rose-600 font-semibold">
                            <XCircle className="w-3.5 h-3.5" /> Denied
                          </span>
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Live PEP Audit Logs (Manager Only) */}
      <div className="bg-white rounded-2xl border border-slate-200/80 p-5 shadow-2xs">
        <div className="flex items-center justify-between mb-3">
          <h3 className="text-sm font-bold text-slate-900">PEP Audit Logs (Manager Only)</h3>
          <button
            onClick={loadAudit}
            className="inline-flex items-center gap-1 text-xs font-semibold text-slate-600 hover:text-slate-900"
          >
            <RefreshCw className="w-3.5 h-3.5" /> Refresh
          </button>
        </div>

        {logsDeniedReason ? (
          <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-800 flex items-center gap-2">
            <Lock className="w-4 h-4 shrink-0" />
            <span>
              <strong>ACCESS DENIED:</strong> {logsDeniedReason} Switch to <strong>Manager</strong> to inspect audit logs.
            </span>
          </div>
        ) : (
          <div className="overflow-x-auto border border-slate-200 rounded-xl">
            <table className="w-full text-left text-xs border-collapse">
              <thead>
                <tr className="bg-slate-50 border-b border-slate-200 text-[11px] font-semibold text-slate-500">
                  <th className="py-2 px-3">ID</th>
                  <th className="py-2 px-3">Role</th>
                  <th className="py-2 px-3">Action</th>
                  <th className="py-2 px-3">Resource</th>
                  <th className="py-2 px-3">Decision</th>
                  <th className="py-2 px-3">Reason / Detail</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {logs.map((log) => (
                  <tr key={log.audit_id}>
                    <td className="py-2 px-3 font-mono text-slate-400">#{log.audit_id}</td>
                    <td className="py-2 px-3 font-semibold uppercase">{log.actor_role}</td>
                    <td className="py-2 px-3 font-mono">{log.action}</td>
                    <td className="py-2 px-3 font-mono text-slate-600">{log.resource}</td>
                    <td className="py-2 px-3">
                      <span
                        className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold ${
                          log.decision === "ALLOW"
                            ? "bg-emerald-50 text-emerald-700"
                            : "bg-rose-50 text-rose-700"
                        }`}
                      >
                        {log.decision === "ALLOW" ? (
                          <CheckCircle2 className="w-3 h-3" />
                        ) : (
                          <ShieldAlert className="w-3 h-3" />
                        )}
                        {log.decision}
                      </span>
                    </td>
                    <td className="py-2 px-3 text-slate-600 max-w-md truncate" title={log.reason}>
                      {log.reason}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
