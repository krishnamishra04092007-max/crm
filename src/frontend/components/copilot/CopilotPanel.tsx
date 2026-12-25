"use client";

import React, { useEffect, useRef, useState } from "react";
import {
  ArrowUp,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Plus,
  ShieldAlert,
  Sparkles,
  X,
} from "lucide-react";
import { useRbac } from "../../providers/RbacProvider";
import { BlockRenderer, CopilotBlock, CopilotTable, CopilotTableCard } from "./BlockRenderer";

interface TraceStep {
  label: string;
  status: "complete" | "denied" | "replaced";
  detail: string;
}

interface CopilotSource {
  doc_key?: string;
  doc_type?: string;
  similarity?: number;
}

interface CopilotProvenance {
  query_id?: string | null;
  columns?: string[];
  row_count?: number;
  chunks?: string[];
  number_check?: "passed" | "replaced" | "skipped";
}

interface CopilotMessage {
  id: string;
  sender: "user" | "assistant";
  text: string;
  decision?: "ALLOW" | "DENY";
  auditId?: number;
  steps?: TraceStep[];
  table?: CopilotTable | null;
  blocks?: CopilotBlock[];
  sources?: CopilotSource[];
  provenance?: CopilotProvenance;
  allowedDocTypes?: string[];
  writingSummary?: boolean;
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

export function CopilotPanel({ onClose }: { onClose?: () => void }) {
  const { session } = useRbac();
  const [messages, setMessages] = useState<CopilotMessage[]>(() => {
    if (!session) return [];
    return [
      {
        id: "welcome-1",
        sender: "assistant",
        text: `Commerce & CRM AI is active under role **${session.role}**. Ask a question about our product catalog, revenue trends, or CRM pipeline.`,
      },
    ];
  });
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [plusMenuOpen, setPlusMenuOpen] = useState(false);
  const [expandedSteps, setExpandedSteps] = useState<Record<string, boolean>>({});
  const scrollRef = useRef<HTMLDivElement>(null);
  const plusMenuRef = useRef<HTMLDivElement>(null);
  const plusButtonRef = useRef<HTMLButtonElement>(null);
  const quickPromptsRef = useRef<HTMLDivElement>(null);
  const msgSeqRef = useRef(0);

  useEffect(() => {
    if (!plusMenuOpen) return;
    const handlePointerDown = (e: MouseEvent) => {
      if (plusMenuRef.current && !plusMenuRef.current.contains(e.target as Node)) {
        setPlusMenuOpen(false);
      }
    };
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        setPlusMenuOpen(false);
        plusButtonRef.current?.focus();
      }
    };
    document.addEventListener("mousedown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [plusMenuOpen]);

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

    const assistantId = `a-${seq}`;
    let gotAnswer = false;

    const fallbackToAsk = async () => {
      const res = await fetch("/api/copilot/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: q, history: recentHistory }),
      });
      const data = await res.json();
      const assistantMsg: CopilotMessage = {
        id: assistantId,
        sender: "assistant",
        text: data.answer || data.error || "Unable to respond.",
        decision: data.decision,
        auditId: data.audit_id,
        steps: data.steps,
        table: data.table,
        blocks: data.decision === "DENY" ? [] : data.blocks,
        provenance: data.provenance,
        allowedDocTypes: data.allowed_doc_types,
        writingSummary: false,
      };
      setMessages((prev) => {
        const idx = prev.findIndex((m) => m.id === assistantId);
        if (idx >= 0) {
          const next = [...prev];
          next[idx] = assistantMsg;
          return next;
        }
        return [...prev, assistantMsg];
      });
    };

    try {
      const res = await fetch("/api/copilot/ask-stream", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: q, history: recentHistory }),
      });
      if (res.status === 401) {
        const data = await res.json().catch(() => ({}));
        setMessages((prev) => [
          ...prev,
          {
            id: assistantId,
            sender: "assistant",
            text: data.answer || data.error || data.detail || "Unable to respond.",
            decision: data.decision,
          },
        ]);
        return;
      }
      if (!res.ok || !res.body) {
        await fallbackToAsk();
        return;
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      const handleEvent = (evt: Record<string, unknown>) => {
        const eventName = evt.event;
        if (eventName === "meta") {
          const metaMsg: CopilotMessage = {
            id: assistantId,
            sender: "assistant",
            text: "",
            decision: "ALLOW",
            steps: (evt.steps as TraceStep[]) || [],
            table: (evt.table as CopilotTable | null) ?? null,
            blocks: (evt.blocks as CopilotBlock[]) || [],
            sources: (evt.sources as CopilotSource[]) || [],
            provenance: evt.provenance as CopilotProvenance | undefined,
            allowedDocTypes: (evt.allowed_doc_types as string[]) || [],
            writingSummary: true,
          };
          setMessages((prev) => [...prev, metaMsg]);
          setSending(false);
        } else if (eventName === "answer") {
          gotAnswer = true;
          const isDeny = evt.decision === "DENY";
          setMessages((prev) => {
            const idx = prev.findIndex((m) => m.id === assistantId);
            const updated: CopilotMessage = {
              ...(idx >= 0 ? prev[idx] : { id: assistantId, sender: "assistant" as const }),
              text: String(evt.text || ""),
              decision: (evt.decision as "ALLOW" | "DENY") || "ALLOW",
              auditId: evt.audit_id as number | undefined,
              steps: (evt.steps as TraceStep[]) || (idx >= 0 ? prev[idx].steps : undefined),
              table: isDeny ? null : idx >= 0 ? prev[idx].table : null,
              blocks: isDeny ? [] : idx >= 0 ? prev[idx].blocks : [],
              provenance: isDeny
                ? undefined
                : (evt.provenance as CopilotProvenance | undefined) ?? (idx >= 0 ? prev[idx].provenance : undefined),
              writingSummary: false,
            };
            if (idx >= 0) {
              const next = [...prev];
              next[idx] = updated;
              return next;
            }
            return [...prev, updated];
          });
        } else if (eventName === "error") {
          throw new Error(String(evt.message || "Stream error"));
        }
      };

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop() ?? "";
        for (const line of lines) {
          const trimmed = line.trim();
          if (!trimmed) continue;
          handleEvent(JSON.parse(trimmed));
        }
      }
      if (buffer.trim()) {
        handleEvent(JSON.parse(buffer.trim()));
      }
      if (!gotAnswer) {
        await fallbackToAsk();
      }
    } catch {
      if (!gotAnswer) {
        await fallbackToAsk();
      }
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
                  : session.role === "hr"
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
              {/* Structured blocks (charts, metrics, table) or fallback table card */}
              {!isDenied && msg.blocks && msg.blocks.length > 0 ? (
                <BlockRenderer blocks={msg.blocks} title={msg.table?.title} />
              ) : (
                !isDenied &&
                msg.table &&
                msg.table.rows.length > 0 && (
                  <CopilotTableCard
                    columns={msg.table.columns}
                    rows={msg.table.rows}
                    title={msg.table.title}
                  />
                )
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
                            : step.status === "replaced"
                            ? "bg-amber-50/70 border-amber-200 text-amber-800"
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
                            ) : step.status === "replaced" ? (
                              <ShieldAlert className="w-3.5 h-3.5 text-amber-600 shrink-0" />
                            ) : (
                              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
                            )}
                            <span className="font-medium truncate">{step.label}</span>
                            <span
                              className={`text-[10px] font-semibold px-1.5 py-0.2 rounded ${
                                step.status === "denied"
                                  ? "bg-rose-100 text-rose-700"
                                  : step.status === "replaced"
                                  ? "bg-amber-100 text-amber-700"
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

              {/* Sources chips (if any) */}
              {!isDenied && msg.sources && msg.sources.length > 0 && (
                <div className="flex flex-wrap gap-1 px-1">
                  {msg.sources.slice(0, 4).map((s, idx) => (
                    <span
                      key={`${msg.id}-src-${idx}`}
                      className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 border border-slate-200/70"
                    >
                      {s.doc_key || s.doc_type}
                    </span>
                  ))}
                </div>
              )}

              {/* Grounded Narrative, Writing Summary Placeholder, or RBAC Deny Banner */}
              <div
                className={`text-xs leading-relaxed rounded-xl p-3 ${
                  isDenied
                    ? "bg-rose-50 border border-rose-200 text-rose-800"
                    : "text-slate-700"
                }`}
              >
                {msg.writingSummary ? (
                  <div className="flex items-center gap-2 text-slate-400">
                    <span className="h-2 w-2 rounded-full bg-amber-400 animate-ping" />
                    Writing summary...
                  </div>
                ) : (
                  <p className="whitespace-pre-line">{renderFormattedText(msg.text)}</p>
                )}
                {!isDenied && !msg.writingSummary && msg.provenance && (
                  <div className="mt-2 flex flex-wrap items-center gap-1.5">
                    {msg.provenance.query_id && (
                      <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 border border-slate-200/70">
                        Data: {msg.provenance.query_id} · {msg.provenance.row_count ?? 0} rows
                      </span>
                    )}
                    {msg.provenance.number_check === "passed" && (
                      <span className="text-[10px] font-semibold px-1.5 py-0.5 rounded bg-emerald-50 text-emerald-700 border border-emerald-200/70">
                        Numbers verified
                      </span>
                    )}
                    {msg.provenance.number_check === "replaced" && (
                      <span className="text-[10px] font-semibold px-1.5 py-0.5 rounded bg-amber-50 text-amber-700 border border-amber-200/70">
                        Answer replaced: figures not verified
                      </span>
                    )}
                  </div>
                )}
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
        <div ref={quickPromptsRef} className="flex flex-wrap gap-1.5">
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
          <div ref={plusMenuRef} className="relative flex items-center">
            {plusMenuOpen && (
              <div
                role="menu"
                aria-label="Add options"
                className="absolute bottom-full left-0 mb-2 w-56 rounded-xl border border-slate-200 bg-white p-1.5 shadow-lg z-20"
              >
                <button
                  type="button"
                  role="menuitem"
                  disabled
                  aria-disabled="true"
                  className="w-full flex items-center justify-between px-2.5 py-1.5 rounded-lg text-left text-xs text-slate-400 cursor-not-allowed"
                >
                  <span>Attach PDF</span>
                  <span className="text-[10px] text-slate-400">coming soon</span>
                </button>
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setPlusMenuOpen(false);
                    quickPromptsRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
                    const firstChip = quickPromptsRef.current?.querySelector("button");
                    firstChip?.focus();
                  }}
                  className="w-full flex items-center justify-between px-2.5 py-1.5 rounded-lg text-left text-xs text-slate-700 hover:bg-slate-100 transition-colors"
                >
                  <span>Quick questions</span>
                </button>
              </div>
            )}
            <button
              ref={plusButtonRef}
              type="button"
              aria-label="Add"
              aria-haspopup="menu"
              aria-expanded={plusMenuOpen}
              onClick={() => setPlusMenuOpen((prev) => !prev)}
              className="text-slate-400 hover:text-slate-700 transition-colors"
            >
              <Plus className="w-4 h-4" />
            </button>
          </div>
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
          RBAC RAG · local models via Ollama · Role: {session?.role ?? "guest"}
        </div>
      </div>
    </aside>
  );
}
