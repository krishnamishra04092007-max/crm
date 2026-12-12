"use client";

import React, { useEffect, useRef, useState } from "react";
import {
  ArrowUp,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Database,
  Plus,
  ShieldAlert,
  Sparkles,
  X,
} from "lucide-react";
import { useRbac } from "../../providers/RbacProvider";

interface TraceStep {
  label: string;
  status: "complete" | "denied";
  detail: string;
}

interface CopilotTable {
  query_id: string;
  title: string;
  columns: string[];
  rows: Record<string, unknown>[];
}

interface CopilotMessage {
  id: string;
  sender: "user" | "assistant";
  text: string;
  decision?: "ALLOW" | "DENY";
  auditId?: number;
  steps?: TraceStep[];
  table?: CopilotTable | null;
  allowedDocTypes?: string[];
}

const QUICK_PROMPTS = [
  "Monthly revenue trend",
  "Product catalog & margins",
  "Warehouse stock alerts",
  "Customer emails & PII",
];

function renderFormattedText(text: string): React.ReactNode {
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return parts.map((part, idx) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return (
        <strong key={idx} className="font-semibold text-slate-900">
          {part.slice(2, -2)}
        </strong>
      );
    }
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
      return (
        <code key={idx} className="px-1 py-0.5 rounded bg-slate-100 text-slate-800 font-mono text-[11px]">
          {part.slice(1, -1)}
        </code>
      );
    }
    return <React.Fragment key={idx}>{part}</React.Fragment>;
  });
}

function formatCellValue(col: string, val: unknown): string {
  if (val === null || val === undefined) return "—";
  if (typeof val === "number") {
    if (/price|sales|revenue|profit|cost|margin|amount|value/i.test(col)) {
      return `$${val.toLocaleString("en-US", { maximumFractionDigits: 2 })}`;
    }
    if (/pct|growth/i.test(col)) {
      return `${val > 0 ? "+" : ""}${val}%`;
    }
    return val.toLocaleString("en-US");
  }
  return String(val);
}

export function CopilotPanel({ onClose }: { onClose?: () => void }) {
  const { session } = useRbac();
  const [messages, setMessages] = useState<CopilotMessage[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [expandedSteps, setExpandedSteps] = useState<Record<string, boolean>>({});
  const scrollRef = useRef<HTMLDivElement>(null);
  const msgSeqRef = useRef(0);

  // Load an initial live summary card matching the screenshot on first mount / role switch
  useEffect(() => {
    if (!session) return;
    let active = true;
    fetch("/api/copilot/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question: "Show monthly revenue trend and catalog overview" }),
    })
      .then((r) => r.json())
      .then((data) => {
        if (!active || !data.answer) return;
        setMessages([
          {
            id: "welcome-1",
            sender: "assistant",
            text: `Commerce & CRM AI is active under role **${session.role}**. I enforce RBAC policies across SQL projections and RAG vector retrieval.`,
            decision: data.decision,
            auditId: data.audit_id,
            steps: data.steps,
            table: data.table,
            allowedDocTypes: data.allowed_doc_types,
          },
        ]);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [session?.role]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages, sending]);

  const sendQuestion = async (questionText: string) => {
    const q = questionText.trim();
    if (!q || sending) return;

    msgSeqRef.current += 1;
    const seq = msgSeqRef.current;
    const userMsg: CopilotMessage = {
      id: `u-${seq}`,
      sender: "user",
      text: q,
    };
    const recentHistory = messages.slice(-6).map((m) => ({
      sender: m.sender,
      text: m.text,
    }));

    setMessages((prev) => [...prev, userMsg]);
    setInput("");
    setSending(true);

    try {
      const res = await fetch("/api/copilot/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: q, history: recentHistory }),
      });
      const data = await res.json();
      const assistantMsg: CopilotMessage = {
        id: `a-${seq}`,
        sender: "assistant",
        text: data.answer || data.error || "Unable to respond.",
        decision: data.decision,
        auditId: data.audit_id,
        steps: data.steps,
        table: data.table,
        allowedDocTypes: data.allowed_doc_types,
      };
      setMessages((prev) => [...prev, assistantMsg]);
    } finally {
      setSending(false);
    }
  };

  return (
    <aside className="w-[360px] xl:w-[400px] shrink-0 bg-white border-l border-slate-200 flex flex-col h-full">
      {/* Copilot Header matching screenshot */}
      <div className="h-14 px-4 border-b border-slate-100 flex items-center justify-between shrink-0">
        <div className="flex items-center gap-2">
          <Sparkles className="w-4 h-4 text-amber-500" />
          <span className="text-sm font-semibold text-slate-900">Commerce &amp; CRM AI</span>
          {session && (
            <span
              className={`text-[10px] font-bold uppercase px-1.5 py-0.5 rounded ${
                session.role === "manager"
                  ? "bg-emerald-50 text-emerald-700 border border-emerald-200"
                  : session.role === "analyst"
                  ? "bg-blue-50 text-blue-700 border border-blue-200"
                  : "bg-amber-50 text-amber-700 border border-amber-200"
              }`}
            >
              {session.role}
            </span>
          )}
        </div>
        {onClose && (
          <button
            onClick={onClose}
            className="p-1 rounded-md text-slate-400 hover:text-slate-700 hover:bg-slate-100"
            title="Close Copilot"
          >
            <X className="w-4 h-4" />
          </button>
        )}
      </div>

      {/* Chat Stream */}
      <div ref={scrollRef} className="flex-1 overflow-y-auto p-4 space-y-4">
        {messages.map((msg) => {
          if (msg.sender === "user") {
            return (
              <div key={msg.id} className="flex justify-end">
                <div className="bg-slate-100 text-slate-800 text-xs leading-relaxed px-3.5 py-2.5 rounded-2xl max-w-[85%]">
                  {msg.text}
                </div>
              </div>
            );
          }

          const isDenied = msg.decision === "DENY";
          return (
            <div key={msg.id} className="space-y-2.5">
              {/* Inline structured data table card matching screenshot top card */}
              {msg.table && msg.table.rows.length > 0 && (
                <div className="bg-slate-50/80 border border-slate-200/80 rounded-xl overflow-hidden">
                  <div className="px-3 py-2 border-b border-slate-200/70 flex items-center justify-between bg-white">
                    <span className="text-[11px] font-bold text-slate-700 flex items-center gap-1.5">
                      <Database className="w-3 h-3 text-amber-500" />
                      {msg.table.title}
                    </span>
                    <span className="text-[10px] font-mono text-slate-400">
                      {msg.table.rows.length} rows
                    </span>
                  </div>
                  <div className="overflow-x-auto">
                    <table className="w-full text-[11px] text-left">
                      <thead>
                        <tr className="border-b border-slate-200/70 text-slate-400 bg-slate-50">
                          {msg.table.columns.slice(0, 4).map((col) => (
                            <th key={col} className="py-1.5 px-2.5 font-medium whitespace-nowrap">
                              {col}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100 bg-white">
                        {msg.table.rows.slice(0, 5).map((row, idx) => (
                          <tr key={idx}>
                            {msg.table!.columns.slice(0, 4).map((col) => (
                              <td
                                key={col}
                                className="py-1.5 px-2.5 text-slate-800 font-medium whitespace-nowrap"
                              >
                                {formatCellValue(col, row[col])}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {/* Tool Execution Steps matching screenshot */}
              {msg.steps && msg.steps.length > 0 && (
                <div className="space-y-1.5">
                  {msg.steps.map((step, i) => {
                    const key = `${msg.id}-${i}`;
                    const open = expandedSteps[key] ?? false;
                    return (
                      <div
                        key={key}
                        className={`rounded-xl border px-3 py-2 text-xs ${
                          step.status === "denied"
                            ? "bg-rose-50/70 border-rose-200 text-rose-800"
                            : "bg-slate-50/70 border-slate-200/80 text-slate-700"
                        }`}
                      >
                        <button
                          type="button"
                          onClick={() => setExpandedSteps((prev) => ({ ...prev, [key]: !open }))}
                          className="w-full flex items-center justify-between gap-2 text-left"
                        >
                          <div className="flex items-center gap-2 min-w-0">
                            {step.status === "denied" ? (
                              <ShieldAlert className="w-3.5 h-3.5 text-rose-600 shrink-0" />
                            ) : (
                              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
                            )}
                            <span className="font-medium truncate">{step.label}</span>
                            <span
                              className={`text-[10px] font-semibold px-1.5 py-0.2 rounded ${
                                step.status === "denied"
                                  ? "bg-rose-100 text-rose-700"
                                  : "bg-emerald-50 text-emerald-700"
                              }`}
                            >
                              {step.status}
                            </span>
                          </div>
                          {open ? (
                            <ChevronDown className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                          ) : (
                            <ChevronRight className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                          )}
                        </button>
                        {open && (
                          <div className="mt-1.5 pt-1.5 border-t border-slate-200/60 text-[11px] text-slate-500">
                            {step.detail}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}

              {/* Grounded Narrative or RBAC Deny Banner */}
              <div
                className={`text-xs leading-relaxed rounded-xl p-3 ${
                  isDenied
                    ? "bg-rose-50 border border-rose-200 text-rose-800"
                    : "text-slate-700"
                }`}
              >
                <p className="whitespace-pre-line">{renderFormattedText(msg.text)}</p>
                {msg.auditId && (
                  <div className="mt-1.5 text-[10px] font-mono text-slate-400">
                    PEP Audit #{msg.auditId} · Decision: {msg.decision}
                  </div>
                )}
              </div>
            </div>
          );
        })}

        {sending && (
          <div className="text-xs text-slate-400 flex items-center gap-2 px-2">
            <span className="h-2 w-2 rounded-full bg-amber-400 animate-ping" />
            Evaluating RBAC policy &amp; querying RAG chunks...
          </div>
        )}
      </div>

      {/* Quick Prompt Chips + Input Composer matching screenshot */}
      <div className="p-3 border-t border-slate-100 space-y-2.5 bg-white">
        <div className="flex flex-wrap gap-1.5">
          {QUICK_PROMPTS.map((qp) => (
            <button
              key={qp}
              type="button"
              onClick={() => sendQuestion(qp)}
              className="text-[11px] font-medium px-2.5 py-1 rounded-full bg-slate-100 hover:bg-amber-50 hover:text-amber-800 text-slate-600 transition-colors"
            >
              {qp}
            </button>
          ))}
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            sendQuestion(input);
          }}
          className="flex items-center gap-2 border border-slate-200 rounded-2xl px-3 py-2 bg-white focus-within:border-slate-400 shadow-xs"
        >
          <button
            type="button"
            onClick={() => sendQuestion("Monthly revenue trend")}
            className="text-slate-400 hover:text-slate-700"
            title="Run revenue check"
          >
            <Plus className="w-4 h-4" />
          </button>
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Type a message..."
            className="flex-1 text-xs text-slate-800 placeholder:text-slate-400 focus:outline-none bg-transparent"
          />
          <button
            type="submit"
            disabled={!input.trim() || sending}
            className="h-7 w-7 rounded-full bg-slate-900 hover:bg-slate-800 disabled:bg-slate-200 text-white flex items-center justify-center transition-colors shrink-0"
          >
            <ArrowUp className="w-3.5 h-3.5" />
          </button>
        </form>
        <div className="text-[10px] text-center text-slate-400">
          RBAC RAG (nomic-embed-text × gemma4:12b) · Role: {session?.role ?? "guest"}
        </div>
      </div>
    </aside>
  );
}
