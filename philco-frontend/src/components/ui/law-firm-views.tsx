"use client";

import { useEffect, useMemo, useState } from "react";
import {
  ArrowRight,
  BookOpen,
  Check,
  ChevronDown,
  Download,
  FileText,
  Mail,
  MessageSquare,
  Plug,
  Search,
  Send,
  ShieldCheck,
  Zap,
} from "lucide-react";
import {
  USD_TO_INR,
  formatMoneyAmount,
  type BillingCurrency,
  type TaskItem,
  type TaskStatus,
  type UserRole,
} from "@/data/philcoTypes";
import type { PhilcoWorkspaceData } from "@/services";

export interface DashboardTaskView {
  id: string;
  team: TaskItem["team"];
  matter?: string;
  matterId?: string | null;
  title: string;
  practice: TaskItem["practice"];
  status: TaskStatus;
  owner: string;
  office: string;
  hoursLogged: number;
  due: string;
  summary: string;
  reviewer: string;
}

interface ViewCommonProps {
  role: UserRole;
  currency?: BillingCurrency;
  toast: (msg: string) => void;
  onAskPhilco?: (prompt: string) => void;
  workspace?: PhilcoWorkspaceData | null;
  workspaceLoading?: boolean;
  workspaceError?: string | null;
  onRetryWorkspace?: () => void;
}

export function downloadLawFirmDataset(
  toast: (msg: string) => void,
  role: UserRole,
  workspace?: PhilcoWorkspaceData | null
) {
  if (role !== "manager") {
    toast("Access restricted: only Managers can export firm data.");
    return;
  }
  const blob = new Blob([JSON.stringify(workspace ?? {}, null, 2)], {
    type: "application/json",
  });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "philcoWorkspace.json";
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
  toast("Downloaded philcoWorkspace.json");
}

function WorkspaceStateBox({
  loading,
  error,
  onRetry,
  label,
}: {
  loading?: boolean;
  error?: string | null;
  onRetry?: () => void;
  label: string;
}) {
  if (loading) {
    return (
      <div className="cb-pane p-8 text-center text-[13.5px] cb-muted">
        Loading {label}...
      </div>
    );
  }
  if (error) {
    return (
      <div role="alert" className="cb-pane flex flex-col items-center gap-3 p-8 text-center">
        <p className="text-[13.5px] font-medium text-[var(--cb-down)]">{error}</p>
        {onRetry && (
          <button type="button" onClick={onRetry} className="cb-btn cb-btn-sm">
            Retry
          </button>
        )}
      </div>
    );
  }
  return null;
}

function AccessNotice({
  role,
  required,
}: {
  role: UserRole;
  required: string;
}) {
  return (
    <div className="cb-pane p-6">
      <div className="flex items-start gap-3">
        <span className="cb-well grid h-10 w-10 flex-none place-items-center rounded-[12px]">
          <ShieldCheck size={18} aria-hidden="true" />
        </span>
        <div>
          <h2 className="text-[16px] font-bold tracking-[-0.015em]">
            Restricted by Ethical Wall
          </h2>
          <p className="cb-muted mt-1 text-[13.5px]">
            Current clearance (<strong className="uppercase">{role}</strong>) does not include {required}. Switch to a cleared section or ask Philco for permitted instructions.
          </p>
        </div>
      </div>
    </div>
  );
}

/* =========================================================================
   1. Matters View (Manager)
   ========================================================================= */
export function MattersView({
  role,
  currency = "INR",
  toast,
  onAskPhilco,
  workspace,
  workspaceLoading,
  workspaceError,
  onRetryWorkspace,
}: ViewCommonProps) {
  const [query, setQuery] = useState("");
  const [practice, setPractice] = useState("all");

  if (role !== "manager") {
    return <AccessNotice role={role} required="client matter budgets and WIP financials" />;
  }

  if (!workspace && (workspaceLoading || workspaceError)) {
    return (
      <WorkspaceStateBox
        loading={workspaceLoading}
        error={workspaceError}
        onRetry={onRetryWorkspace}
        label="matters"
      />
    );
  }

  const practiceAreas = workspace?.practice_areas ?? [];
  const practiceNameMap = new Map(practiceAreas.map((pa) => [pa.id, pa.name]));
  const matters = (workspace?.matters ?? []).map((m) => ({
    ...m,
    practiceName: m.practice ?? practiceNameMap.get(m.practiceAreaId ?? "") ?? m.practiceAreaId ?? "Practice",
  }));
  const practices = [
    "all",
    ...Array.from(new Set(matters.map((m) => m.practiceName))).filter(Boolean),
  ];
  const filtered = matters.filter((m) => {
    const matchPractice = practice === "all" || m.practiceName === practice;
    const q = query.trim().toLowerCase();
    const matchQ =
      !q ||
      m.id.toLowerCase().includes(q) ||
      m.name.toLowerCase().includes(q) ||
      m.clientName.toLowerCase().includes(q) ||
      m.lead.toLowerCase().includes(q);
    return matchPractice && matchQ;
  });

  const totalWip = matters.reduce((s, m) => s + (m.wipUsd ?? 0), 0);
  const totalCap = matters.reduce((s, m) => s + (m.budgetCapUsd ?? 0), 0);
  const totalMattersCount = workspace?.metadata?.totals?.matters ?? matters.length;

  return (
    <div className="grid gap-4 pb-4">
      <div className="grid grid-cols-2 gap-3.5 xl:grid-cols-4">
        <div className="cb-pane p-4">
          <p className="cb-muted text-[12px] font-semibold">Active Matters</p>
          <p className="mt-1 text-[24px] font-bold tracking-[-0.02em]">{totalMattersCount.toLocaleString()}</p>
          <p className="cb-faint mt-1 text-[12px]">
            {totalMattersCount > matters.length
              ? `Showing ${matters.length} of ${totalMattersCount.toLocaleString()} matters`
              : `Across ${practiceAreas.length || 4} India practice groups`}
          </p>
        </div>
        <div className="cb-pane p-4">
          <p className="cb-muted text-[12px] font-semibold">Recorded WIP</p>
          <p className="mt-1 text-[24px] font-bold tracking-[-0.02em]">{formatMoneyAmount(totalWip, currency, true)}</p>
          <p className="cb-faint mt-1 text-[12px]">Unbilled + billable work in progress</p>
        </div>
        <div className="cb-pane p-4">
          <p className="cb-muted text-[12px] font-semibold">Authorized Budget Caps</p>
          <p className="mt-1 text-[24px] font-bold tracking-[-0.02em]">{formatMoneyAmount(totalCap, currency, true)}</p>
          <p className="cb-faint mt-1 text-[12px]">Combined client fee caps</p>
        </div>
        <div className="cb-pane p-4">
          <p className="cb-muted text-[12px] font-semibold">WIP vs. Cap Ratio</p>
          <p className="mt-1 text-[24px] font-bold tracking-[-0.02em]">
            {totalCap > 0 ? `${Math.round((totalWip / totalCap) * 100)}%` : "0%"}
          </p>
          <p className="cb-faint mt-1 text-[12px]">Within engagement thresholds</p>
        </div>
      </div>

      <section className="cb-pane p-4 sm:p-5">
        <div className="mb-4 flex flex-wrap items-center gap-3">
          <div className="relative min-w-[220px] flex-1 max-w-[360px]">
            <Search size={15} className="cb-faint pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2" aria-hidden="true" />
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search matter ID, client, or lead partner..."
              className="cb-input !h-9 !rounded-full !pl-9 text-[13px]"
            />
          </div>
          <div className="flex flex-wrap gap-1.5">
            {practices.map((p) => (
              <button
                key={p}
                type="button"
                onClick={() => setPractice(p)}
                className={`cb-btn cb-btn-sm ${practice === p ? "cb-btn-ink" : ""}`}
              >
                {p === "all" ? "All Practices" : p}
              </button>
            ))}
          </div>
          <button
            type="button"
            onClick={() => downloadLawFirmDataset(toast, role, workspace)}
            className="cb-btn cb-btn-sm ml-auto"
          >
            <Download size={14} aria-hidden="true" />
            Workspace JSON
          </button>
        </div>

        {filtered.length === 0 ? (
          <div className="cb-muted py-10 text-center text-[13px]">
            No matters match the current filter.
          </div>
        ) : (
        <div className="grid gap-3 md:grid-cols-2">
          {filtered.map((m) => {
            const pct = m.budgetCapUsd > 0 ? Math.min(100, Math.round((m.wipUsd / m.budgetCapUsd) * 100)) : 0;
            return (
              <article
                key={m.id}
                className="flex flex-col justify-between gap-3 rounded-[16px] bg-[var(--cb-glass-2)] p-4 shadow-[inset_0_0_0_1px_var(--cb-line)]"
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2 text-[11.5px] font-semibold uppercase tracking-[0.04em] cb-faint">
                      <span>{m.id}</span>
                      <span>·</span>
                      <span>{m.practiceName}</span>
                      <span>·</span>
                      <span>{m.office}</span>
                    </div>
                    <h3 className="mt-1 text-[15px] font-bold tracking-[-0.015em]">
                      {m.name}
                    </h3>
                    <p className="cb-muted text-[13px]">
                      {m.clientName} · Lead: {m.lead}
                    </p>
                  </div>
                  <span className="cb-well rounded-full px-2.5 py-1 text-[11.5px] font-semibold">
                    {m.status}
                  </span>
                </div>

                <div>
                  <div className="mb-1.5 flex items-center justify-between text-[12px]">
                    <span className="cb-muted">WIP {formatMoneyAmount(m.wipUsd, currency)}</span>
                    <span className="cb-faint">Cap {formatMoneyAmount(m.budgetCapUsd, currency)} ({pct}%)</span>
                  </div>
                  <div className="cb-well h-2 overflow-hidden rounded-full">
                    <div
                      className="h-full rounded-full bg-[var(--cb-primary)]"
                      style={{ width: `${pct}%` }}
                    />
                  </div>
                </div>

                <div className="flex items-center justify-between border-t border-[var(--cb-line)] pt-2.5 text-[12px]">
                  <span className="cb-faint">Opened {m.openDate}</span>
                  {onAskPhilco && (
                    <button
                      type="button"
                      onClick={() => onAskPhilco(`Show Q4 realization & open blockers for ${m.id} (${m.name})`)}
                      className="inline-flex items-center gap-1 font-semibold hover:underline"
                    >
                      Ask Philco
                    </button>
                  )}
                </div>
              </article>
            );
          })}
        </div>
        )}
      </section>
    </div>
  );
}

/* =========================================================================
   2. Clients View (Manager full / HR conflict directory)
   ========================================================================= */
export function ClientsView({
  role,
  currency = "INR",
  toast,
  workspace,
  workspaceLoading,
  workspaceError,
  onRetryWorkspace,
}: ViewCommonProps) {
  const [query, setQuery] = useState("");

  if (role === "intern") {
    return <AccessNotice role={role} required="client roster and conflict directory" />;
  }

  if (!workspace && (workspaceLoading || workspaceError)) {
    return (
      <WorkspaceStateBox
        loading={workspaceLoading}
        error={workspaceError}
        onRetry={onRetryWorkspace}
        label="clients"
      />
    );
  }

  const isManager = role === "manager";
  const allClients = workspace?.clients ?? [];
  const totalClientsCount = workspace?.metadata?.totals?.clients ?? allClients.length;
  const clients = allClients.filter((c) => {
    const q = query.trim().toLowerCase();
    return (
      !q ||
      c.name.toLowerCase().includes(q) ||
      c.industry.toLowerCase().includes(q) ||
      c.office.toLowerCase().includes(q) ||
      c.leadPartner.toLowerCase().includes(q)
    );
  });

  const totalRetainers = allClients.reduce((s, c) => s + (c.retainerUsd ?? 0), 0);
  const totalYtd = allClients.reduce((s, c) => s + (c.billedYtdUsd ?? 0), 0);

  return (
    <div className="grid gap-4 pb-4">
      <div className="grid grid-cols-2 gap-3.5 xl:grid-cols-4">
        <div className="cb-pane p-4">
          <p className="cb-muted text-[12px] font-semibold">Client Accounts</p>
          <p className="mt-1 text-[24px] font-bold tracking-[-0.02em]">{totalClientsCount.toLocaleString()}</p>
          <p className="cb-faint mt-1 text-[12px]">
            {totalClientsCount > allClients.length
              ? `Showing ${allClients.length} of ${totalClientsCount.toLocaleString()} clients`
              : "Indian corporate & litigation"}
          </p>
        </div>
        <div className="cb-pane p-4">
          <p className="cb-muted text-[12px] font-semibold">Active Retainers</p>
          <p className="mt-1 text-[24px] font-bold tracking-[-0.02em]">
            {isManager ? formatMoneyAmount(totalRetainers, currency, true) : "Restricted"}
          </p>
          <p className="cb-faint mt-1 text-[12px]">
            {isManager ? "Trust & standing retainers" : "Manager clearance required"}
          </p>
        </div>
        <div className="cb-pane p-4">
          <p className="cb-muted text-[12px] font-semibold">Billed YTD</p>
          <p className="mt-1 text-[24px] font-bold tracking-[-0.02em]">
            {isManager ? formatMoneyAmount(totalYtd, currency, true) : "Restricted"}
          </p>
          <p className="cb-faint mt-1 text-[12px]">
            {isManager ? "Across active client ledgers" : "Manager clearance required"}
          </p>
        </div>
        <div className="cb-pane p-4">
          <p className="cb-muted text-[12px] font-semibold">Conflict Entities Indexed</p>
          <p className="mt-1 text-[24px] font-bold tracking-[-0.02em]">
            {(totalClientsCount * 4).toLocaleString()}
          </p>
          <p className="cb-faint mt-1 text-[12px]">Cleared for HR & onboarding checks</p>
        </div>
      </div>

      <section className="cb-pane overflow-hidden p-4 sm:p-5">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div className="relative w-full max-w-[340px]">
            <Search size={15} className="cb-faint pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2" aria-hidden="true" />
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search client, industry, partner, or office..."
              className="cb-input !h-9 !rounded-full !pl-9 text-[13px]"
            />
          </div>
          {isManager && (
            <button
              type="button"
              onClick={() => toast("Conflict clearance export prepared")}
              className="cb-btn cb-btn-sm"
            >
              <Download size={14} aria-hidden="true" />
              Export Directory
            </button>
          )}
        </div>

        <div className="overflow-x-auto">
          <table className="w-full min-w-[680px] border-collapse text-left text-[13.5px]">
            <thead>
              <tr className="border-b border-[var(--cb-line)] text-[11.5px] font-semibold uppercase tracking-[0.05em] cb-faint">
                <th className="py-2.5 pr-3">ID</th>
                <th className="py-2.5 pr-3">Client & Industry</th>
                <th className="py-2.5 pr-3">Lead Partner</th>
                <th className="py-2.5 pr-3">Office</th>
                <th className="py-2.5 pr-3">Status</th>
                <th className="py-2.5 pr-3">Retainer</th>
                <th className="py-2.5 text-right">Billed YTD</th>
              </tr>
            </thead>
            <tbody>
              {clients.map((c) => (
                <tr key={c.id} className="cb-row border-b border-[var(--cb-line)] last:border-b-0">
                  <td className="py-3 pr-3 font-mono text-[12px] cb-faint">{c.id}</td>
                  <td className="py-3 pr-3">
                    <div className="font-semibold">{c.name}</div>
                    <div className="cb-faint text-[12px]">{c.industry}</div>
                  </td>
                  <td className="py-3 pr-3">{c.leadPartner}</td>
                  <td className="py-3 pr-3">{c.office}</td>
                  <td className="py-3 pr-3">{c.status}</td>
                  <td className="py-3 pr-3 font-medium">
                    {isManager && c.retainerUsd !== undefined ? formatMoneyAmount(c.retainerUsd, currency) : <span className="cb-faint">Masked (HR)</span>}
                  </td>
                  <td className="py-3 text-right font-semibold">
                    {isManager && c.billedYtdUsd !== undefined ? formatMoneyAmount(c.billedYtdUsd, currency) : <span className="cb-faint">Masked (HR)</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}

/* =========================================================================
   3. Review Notes View
   ========================================================================= */
export function ReviewNotesView({ role, toast }: ViewCommonProps) {
  const [topic, setTopic] = useState("Conflict & NDA Screening");
  const [priority, setPriority] = useState("Standard");
  const [noteText, setNoteText] = useState("");
  const [notes, setNotes] = useState([
    {
      id: "RN-42",
      author: "Hannah Reed (HR Operations)",
      topic: "Conflict & NDA Screening",
      status: "Approved",
      time: "Today · 10:15 AM IST",
      body: "Fall 2026 India cohort NDA-2026 packet hashes verified across Mumbai, Bengaluru, and New Delhi.",
    },
    {
      id: "RN-41",
      author: "Mara Vance (Managing Partner)",
      topic: "Practice Standards",
      status: "In Review",
      time: "Yesterday · 4:40 PM IST",
      body: "Ensure all Task Team 1 discovery memos use Memo Template M-04 with Bates prefix VIND-.",
    },
  ]);

  if (role === "intern") {
    return <AccessNotice role={role} required="partner and HR review logs" />;
  }

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (noteText.trim().length < 10) {
      toast("Enter at least 10 characters for a review note");
      return;
    }
    setNotes((prev) => [
      {
        id: `RN-${43 + prev.length}`,
        author: role === "manager" ? "Mara Vance (Managing Partner)" : "Hannah Reed (HR Operations)",
        topic,
        status: priority === "Urgent" ? "Escalated" : "Logged",
        time: "Just now",
        body: noteText.trim(),
      },
      ...prev,
    ]);
    setNoteText("");
    toast("Review note recorded");
  };

  return (
    <div className="grid gap-4 pb-4 lg:grid-cols-[1fr_1.4fr]">
      <form onSubmit={submit} className="cb-pane grid h-fit gap-3.5 p-5">
        <h2 className="text-[16px] font-bold tracking-[-0.015em]">Log Practice Review Note</h2>
        <div>
          <label className="cb-muted mb-1 block text-[12px] font-semibold">Category</label>
          <select className="cb-input" value={topic} onChange={(e) => setTopic(e.target.value)}>
            <option>Conflict & NDA Screening</option>
            <option>Practice Standards</option>
            <option>Bar & CLE Audit</option>
            <option>Client Retainer Review</option>
          </select>
        </div>
        <div>
          <label className="cb-muted mb-1 block text-[12px] font-semibold">Priority</label>
          <div className="flex gap-2">
            {["Standard", "Follow-up", "Urgent"].map((p) => (
              <button
                key={p}
                type="button"
                onClick={() => setPriority(p)}
                className={`cb-btn cb-btn-sm ${priority === p ? "cb-btn-ink" : ""}`}
              >
                {p}
              </button>
            ))}
          </div>
        </div>
        <div>
          <label className="cb-muted mb-1 block text-[12px] font-semibold">Observation / Action Required</label>
          <textarea
            rows={4}
            value={noteText}
            onChange={(e) => setNoteText(e.target.value)}
            placeholder="Record compliance sign-off notes, memo corrections, or onboarding updates..."
            className="cb-input !h-auto py-3 text-[13.5px]"
          />
        </div>
        <button type="submit" className="cb-btn cb-btn-ink">
          <Check size={15} aria-hidden="true" />
          Record Review Note
        </button>
      </form>

      <section className="cb-pane grid h-fit gap-3 p-5">
        <h2 className="text-[16px] font-bold tracking-[-0.015em]">Recent Review Log</h2>
        <div className="grid gap-3">
          {notes.map((n) => (
            <article
              key={n.id}
              className="rounded-[14px] bg-[var(--cb-glass-2)] p-4 shadow-[inset_0_0_0_1px_var(--cb-line)]"
            >
              <div className="flex flex-wrap items-center justify-between gap-2 text-[12px]">
                <span className="font-bold">{n.id} · {n.topic}</span>
                <span className="cb-well rounded-full px-2.5 py-0.5 text-[11px] font-semibold">{n.status}</span>
              </div>
              <p className="mt-2 text-[13.5px] leading-[1.5]">{n.body}</p>
              <p className="cb-faint mt-2 text-[11.5px]">{n.author} · {n.time}</p>
            </article>
          ))}
        </div>
      </section>
    </div>
  );
}

/* =========================================================================
   4. Messages View (3-pane interactive role-scoped inbox)
   ========================================================================= */
export function MessagesView({
  role,
  toast,
  onAskPhilco,
  workspace,
  workspaceLoading,
  workspaceError,
  onRetryWorkspace,
}: ViewCommonProps) {
  const initialThreads = useMemo(() => workspace?.messages ?? [], [workspace?.messages]);

  const [threads, setThreads] = useState(initialThreads);
  useEffect(() => {
    setThreads(initialThreads);
    setSelectedId((prev) =>
      initialThreads.some((t) => t.id === prev) ? prev : initialThreads[0]?.id ?? ""
    );
  }, [initialThreads]);

  const [selectedId, setSelectedId] = useState<string>(initialThreads[0]?.id ?? "");
  const [filter, setFilter] = useState<"all" | "unread">("all");
  const [reply, setReply] = useState("");

  if (!workspace && (workspaceLoading || workspaceError)) {
    return (
      <WorkspaceStateBox
        loading={workspaceLoading}
        error={workspaceError}
        onRetry={onRetryWorkspace}
        label="messages"
      />
    );
  }

  // Server/adapter already scopes messages by role
  const activeThreads = threads;
  const visibleThreads = filter === "unread" ? activeThreads.filter((t) => t.unread) : activeThreads;
  const active = activeThreads.find((t) => t.id === selectedId) ?? activeThreads[0] ?? null;

  const sendReply = (e: React.FormEvent) => {
    e.preventDefault();
    if (!reply.trim() || !active) return;
    const senderName =
      role === "manager" ? "Mara Vance" : role === "hr" ? "Hannah Reed" : "Ian Patel";
    setThreads((prev) =>
      prev.map((t) =>
        t.id === active.id
          ? {
              ...t,
              unread: false,
              agoMinutes: 0,
              sentAt: undefined,
              thread: [
                ...t.thread,
                { from: senderName, text: reply.trim(), time: "Just now" },
              ],
            }
          : t
      )
    );
    setReply("");
    toast(`Reply sent in ${active.channel}`);
  };

  const formatAgo = (mins?: number, sentAt?: string) => {
    if (mins !== undefined) {
      if (mins <= 0) return "now";
      if (mins < 60) return `${mins}m`;
      return `${Math.round(mins / 60)}h`;
    }
    if (sentAt) {
      const d = new Date(sentAt);
      if (!Number.isNaN(d.getTime())) {
        return d.toLocaleDateString("en-IN", { month: "short", day: "numeric" });
      }
      return sentAt.slice(0, 10);
    }
    return "recent";
  };

  const ROLE_TITLE: Record<string, string> = {
    manager: "Manager",
    hr: "HR",
    intern: "Intern",
  };

  const quickReplies =
    role === "intern"
      ? ["Received — updating Task Team 1 brief now.", "Flagged for associate review."]
      : role === "hr"
        ? ["Verification logged in HR Ledger.", "Sent compliance reminder."]
        : ["Reviewed — approved to proceed.", "Flagged for Partner sign-off."];

  if (!activeThreads.length) {
    return <AccessNotice role={role} required="internal channels" />;
  }

  return (
    <div className="grid gap-4 pb-4 xl:grid-cols-[310px_minmax(0,1fr)_270px]">
      {/* Left: Thread List */}
      <aside className="cb-pane flex min-w-0 flex-col overflow-hidden p-3">
        <div className="mb-3 flex min-w-0 items-center justify-between gap-2 px-1">
          <span className="truncate text-[13px] font-bold">Threads ({visibleThreads.length})</span>
          <div className="flex shrink-0 gap-1">
            <button
              type="button"
              onClick={() => setFilter("all")}
              className={`rounded-full px-2.5 py-1 text-[11.5px] font-semibold ${filter === "all" ? "bg-[var(--cb-pill)] text-[var(--cb-on-pill)]" : "cb-muted hover:bg-[var(--cb-well)]"}`}
            >
              All
            </button>
            <button
              type="button"
              onClick={() => setFilter("unread")}
              className={`rounded-full px-2.5 py-1 text-[11.5px] font-semibold ${filter === "unread" ? "bg-[var(--cb-pill)] text-[var(--cb-on-pill)]" : "cb-muted hover:bg-[var(--cb-well)]"}`}
            >
              Unread
            </button>
          </div>
        </div>
        <div className="grid min-w-0 gap-1.5">
          {visibleThreads.map((t) => {
            const on = active?.id === t.id;
            const lastMsg = t.thread[t.thread.length - 1];
            return (
              <button
                key={t.id}
                type="button"
                onClick={() => {
                  setSelectedId(t.id);
                  setThreads((prev) => prev.map((x) => (x.id === t.id ? { ...x, unread: false } : x)));
                }}
                className={`w-full min-w-0 overflow-hidden rounded-[14px] p-3 text-left transition-colors ${
                  on
                    ? "bg-[var(--cb-pill)] text-[var(--cb-on-pill)]"
                    : "bg-[var(--cb-glass-2)] hover:bg-[var(--cb-glass-3)]"
                }`}
              >
                <div className="flex min-w-0 items-center justify-between gap-2 text-[12px] font-semibold">
                  <span className="min-w-0 flex-1 truncate">{t.sender}</span>
                  <span className="flex shrink-0 items-center gap-1.5 whitespace-nowrap text-[11px] opacity-75">
                    {t.unread && <span className="h-1.5 w-1.5 rounded-full bg-current" />}
                    {formatAgo(t.agoMinutes, t.sentAt)}
                  </span>
                </div>
                <p className="mt-1 w-full truncate text-[13px] font-semibold">{t.subject}</p>
                <p className="mt-0.5 w-full truncate text-[11.5px] opacity-75">
                  {lastMsg ? lastMsg.text : t.channel}
                </p>
              </button>
            );
          })}
          {!visibleThreads.length && (
            <div className="rounded-[14px] border border-dashed border-[var(--cb-line-2)] p-4 text-center text-[12px] cb-faint">
              No unread threads
            </div>
          )}
        </div>
      </aside>

      {/* Center: Active Conversation */}
      {active && (
        <section className="cb-pane flex min-h-[460px] min-w-0 flex-col overflow-hidden p-4 sm:p-5">
          <div className="border-b border-[var(--cb-line)] pb-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="min-w-0 flex-1">
                <h2 className="break-words text-[16px] font-bold tracking-[-0.015em]">{active.subject}</h2>
                <p className="cb-faint break-words text-[12.5px]">
                  {active.sender} · {active.roleTitle}
                </p>
              </div>
              <span className="cb-well shrink-0 rounded-full px-2.5 py-1 text-[11.5px] font-semibold">
                {active.channel}
              </span>
            </div>
          </div>

          <div className="flex-1 min-w-0 space-y-3.5 overflow-y-auto py-4">
            {active.thread.map((msg, i) => {
              const isSelf =
                (role === "intern" && msg.from === "Ian Patel") ||
                (role === "hr" && msg.from === "Hannah Reed") ||
                (role === "manager" && msg.from === "Mara Vance");
              return (
                <div key={i} className={`flex min-w-0 flex-col ${isSelf ? "items-end" : "items-start"}`}>
                  <div
                    className={`min-w-0 max-w-[85%] break-words [overflow-wrap:anywhere] rounded-[14px] px-4 py-2.5 text-[13.5px] leading-[1.5] ${
                      isSelf
                        ? "bg-[var(--cb-pill)] text-[var(--cb-on-pill)]"
                        : "bg-[var(--cb-glass-2)] shadow-[inset_0_0_0_1px_var(--cb-line)]"
                    }`}
                  >
                    {msg.text}
                  </div>
                  <span className="cb-faint mt-1 px-1 text-[11px]">
                    {msg.from} · {msg.time}
                  </span>
                </div>
              );
            })}
          </div>

          <div className="space-y-2.5 border-t border-[var(--cb-line)] pt-3">
            <div className="flex flex-wrap gap-1.5">
              {quickReplies.map((qr) => (
                <button
                  key={qr}
                  type="button"
                  onClick={() => setReply(qr)}
                  className="rounded-full bg-[var(--cb-glass-2)] px-3 py-1 text-[11.5px] font-medium cb-muted shadow-[inset_0_0_0_1px_var(--cb-line)] transition-colors hover:bg-[var(--cb-glass-3)] hover:text-[var(--cb-text)]"
                >
                  {qr}
                </button>
              ))}
            </div>
            <form onSubmit={sendReply} className="flex min-w-0 gap-2">
              <input
                type="text"
                value={reply}
                onChange={(e) => setReply(e.target.value)}
                placeholder={`Reply in ${active.channel}...`}
                className="cb-input min-w-0 flex-1 text-[13.5px]"
              />
              <button type="submit" className="cb-btn cb-btn-ink shrink-0">
                <Send size={14} aria-hidden="true" />
                Send
              </button>
            </form>
          </div>
        </section>
      )}

      {/* Right: Context Pane */}
      {active && (
        <aside className="cb-pane flex min-w-0 flex-col justify-between gap-4 overflow-hidden p-4">
          <div className="grid gap-3">
            <div className="flex items-center gap-3">
              <span className="cb-well grid h-10 w-10 shrink-0 place-items-center rounded-full text-[13px] font-bold">
                {active.sender.split(" ").map((w) => w[0]).join("").slice(0, 2)}
              </span>
              <div className="min-w-0">
                <p className="truncate text-[14px] font-bold">{active.sender}</p>
                <p className="cb-faint truncate text-[12px]">{active.roleTitle}</p>
              </div>
            </div>
            <div className="border-t border-[var(--cb-line)] pt-3 text-[12.5px]">
              <p className="cb-faint text-[11px] font-semibold uppercase tracking-[0.04em]">Routing Channel</p>
              <p className="mt-1 font-medium">{active.channel}</p>
            </div>
            <div className="border-t border-[var(--cb-line)] pt-3 text-[12.5px]">
              <p className="cb-faint text-[11px] font-semibold uppercase tracking-[0.04em]">Role Visibility</p>
              <p className="mt-1 font-medium">
                {(active.scope ?? [role]).map((s) => ROLE_TITLE[s] ?? s).join(" · ")}
              </p>
            </div>
            <div className="border-t border-[var(--cb-line)] pt-3 text-[12.5px]">
              <p className="cb-faint text-[11px] font-semibold uppercase tracking-[0.04em]">Thread Messages</p>
              <p className="mt-1 font-medium">{active.thread.length}</p>
            </div>
          </div>

          {onAskPhilco && (
            <button
              type="button"
              onClick={() => onAskPhilco(`Give me guidance for: ${active.subject}`)}
              className="cb-btn w-full"
            >
              <MessageSquare size={14} aria-hidden="true" />
              Ask Philco About Thread
            </button>
          )}
        </aside>
      )}
    </div>
  );
}

/* =========================================================================
   5. Briefings View (Practice Memos)
   ========================================================================= */
export function BriefingsView({ role, toast }: ViewCommonProps) {
  if (role === "intern") {
    return <AccessNotice role={role} required="partner & HR practice briefings" />;
  }

  const memos = [
    {
      id: "MEM-26-14",
      audience: "Manager · HR",
      title: "Fall 2026 Cohort Conflict & NDA Protocol",
      summary: "All incoming Task Team 1 interns require Packet NDA-2026 hash sign-off within 24 hours of onboarding.",
      date: "Oct 17, 2026",
      scope: ["manager", "hr"],
    },
    {
      id: "MEM-26-13",
      audience: "Manager",
      title: "Q4 Clio Utilization & Lockup Reduction Target",
      summary: "Target 42% daily utilization (~3.4 billable hrs/day) and 90% realization ahead of year-end billing close.",
      date: "Oct 14, 2026",
      scope: ["manager"],
    },
    {
      id: "MEM-26-12",
      audience: "Manager · HR",
      title: "State Bar Council & AIBE Renewal Audit",
      summary: "HR Operations is dispatching 14-day compliance reminders ahead of the Oct 30 IST audit cutoff.",
      date: "Oct 10, 2026",
      scope: ["manager", "hr"],
    },
  ].filter((m) => m.scope.includes(role));

  return (
    <div className="grid gap-3.5 pb-4 md:grid-cols-2 xl:grid-cols-3">
      {memos.map((m) => (
        <article key={m.id} className="cb-pane flex flex-col justify-between gap-4 p-5">
          <div>
            <div className="flex items-center justify-between text-[11.5px] font-semibold cb-faint">
              <span>{m.id}</span>
              <span>{m.date}</span>
            </div>
            <h3 className="mt-2 text-[16px] font-bold tracking-[-0.015em]">{m.title}</h3>
            <p className="cb-muted mt-2 text-[13.5px] leading-[1.5]">{m.summary}</p>
          </div>
          <div className="flex items-center justify-between border-t border-[var(--cb-line)] pt-3">
            <span className="cb-well rounded-full px-2.5 py-1 text-[11px] font-semibold">{m.audience}</span>
            <button
              type="button"
              onClick={() => toast(`Acknowledged briefing ${m.id}`)}
              className="cb-btn cb-btn-sm"
            >
              <Mail size={13} aria-hidden="true" />
              Acknowledge
            </button>
          </div>
        </article>
      ))}
    </div>
  );
}

/* =========================================================================
   6. Utilization & Legal Benchmarks View (Clio Legal Trends Dataset)
   ========================================================================= */
export function UtilizationView({
  role,
  currency = "INR",
  toast,
  workspace,
  workspaceLoading,
  workspaceError,
  onRetryWorkspace,
}: ViewCommonProps) {
  if (role !== "manager") {
    return <AccessNotice role={role} required="firm-wide utilization, realization, and billing rates" />;
  }

  if (!workspace && (workspaceLoading || workspaceError)) {
    return (
      <WorkspaceStateBox
        loading={workspaceLoading}
        error={workspaceError}
        onRetry={onRetryWorkspace}
        label="utilization and billing rates"
      />
    );
  }

  const b = workspace?.metadata?.benchmarks;
  const practiceAreas = workspace?.practice_areas ?? [];
  const practiceNameMap = new Map(practiceAreas.map((pa) => [pa.id, pa.name]));
  const billingRates = workspace?.billing_rates ?? [];
  const asOf = workspace?.metadata?.asOf ?? "2025-12-31";

  return (
    <div className="grid gap-4 pb-4">
      {b ? (
        <div className="grid grid-cols-2 gap-3.5 xl:grid-cols-4">
          <div className="cb-pane p-4">
            <p className="cb-muted text-[12px] font-semibold">Firm Utilization Rate</p>
            <p className="mt-1 text-[24px] font-bold tracking-[-0.02em]">
              {Math.round(b.firmUtilizationRate * 100)}%
            </p>
            <p className="cb-faint mt-1 text-[12px]">
              ~{b.dailyBillableHoursAvg}h/day · vs {Math.round(b.industryUtilizationRate * 100)}% Clio baseline
            </p>
          </div>
          <div className="cb-pane p-4">
            <p className="cb-muted text-[12px] font-semibold">Realization Rate</p>
            <p className="mt-1 text-[24px] font-bold tracking-[-0.02em]">
              {Math.round(b.realizationRate * 100)}%
            </p>
            <p className="cb-faint mt-1 text-[12px]">Billed vs recorded time</p>
          </div>
          <div className="cb-pane p-4">
            <p className="cb-muted text-[12px] font-semibold">Collection Rate</p>
            <p className="mt-1 text-[24px] font-bold tracking-[-0.02em]">
              {Math.round(b.collectionRate * 100)}%
            </p>
            <p className="cb-faint mt-1 text-[12px]">Collected vs invoiced</p>
          </div>
          <div className="cb-pane p-4">
            <p className="cb-muted text-[12px] font-semibold">Effective Capture Rate</p>
            <p className="mt-1 text-[24px] font-bold tracking-[-0.02em]">
              {(b.effectiveCaptureRate * 100).toFixed(1)}%
            </p>
            <p className="cb-faint mt-1 text-[12px]">Avg lockup: {b.avgLockupDays} days</p>
          </div>
        </div>
      ) : (
        <div className="cb-pane flex items-center justify-between px-4 py-3 text-[12.5px] cb-muted">
          <span>Practice area capacity &amp; standard billing rate card</span>
          <span className="cb-faint">Data as of {asOf}</span>
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <section className="cb-pane p-5">
          <div className="mb-4 flex items-center justify-between gap-2">
            <div>
              <h2 className="text-[16px] font-bold tracking-[-0.015em]">Practice Area Capacity</h2>
              <p className="cb-faint text-[12.5px]">Monthly target billable hours &amp; headcount allocation</p>
            </div>
            <button
              type="button"
              onClick={() => downloadLawFirmDataset(toast, role, workspace)}
              className="cb-btn cb-btn-sm"
            >
              <Download size={13} aria-hidden="true" />
              Export JSON
            </button>
          </div>
          <div className="grid gap-3">
            {practiceAreas.map((pa) => (
              <div
                key={pa.id}
                className="rounded-[14px] bg-[var(--cb-glass-2)] p-3.5 shadow-[inset_0_0_0_1px_var(--cb-line)]"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-[14px]">{pa.name}</span>
                  <span className="text-[12.5px] font-semibold">
                    {pa.monthlyTargetHours.toLocaleString()} hrs/mo
                  </span>
                </div>
                {pa.description && <p className="cb-faint mt-1 text-[12.5px]">{pa.description}</p>}
                <div className="mt-2.5 flex items-center justify-between text-[11.5px] cb-muted">
                  <span>{pa.headcount} professionals</span>
                  <span>{pa.billingModel}</span>
                </div>
              </div>
            ))}
          </div>
        </section>

        <section className="cb-pane p-5">
          <h2 className="text-[16px] font-bold tracking-[-0.015em]">Standard Billing Rate Card</h2>
          <p className="cb-faint mb-4 text-[12.5px]">
            Hourly fee schedule across practice groups ({currency}/hr)
          </p>
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-[13px]">
              <thead>
                <tr className="border-b border-[var(--cb-line)] text-[11px] font-semibold uppercase tracking-[0.05em] cb-faint">
                  <th className="py-2 pr-3">Role Title</th>
                  <th className="py-2 pr-3">Practice</th>
                  <th className="py-2 pr-3">Seniority</th>
                  <th className="py-2 text-right">Rate ({currency})</th>
                </tr>
              </thead>
              <tbody>
                {billingRates.map((r) => {
                  const practiceLabel =
                    r.practice ?? practiceNameMap.get(r.practiceAreaId ?? "") ?? r.practiceAreaId ?? "—";
                  const inr = r.hourlyRateInr ?? Math.round(r.hourlyRateUsd * USD_TO_INR);
                  return (
                    <tr key={r.id} className="cb-row border-b border-[var(--cb-line)] last:border-b-0">
                      <td className="py-2.5 pr-3 font-semibold">{r.roleTitle}</td>
                      <td className="py-2.5 pr-3 cb-muted">{practiceLabel}</td>
                      <td className="py-2.5 pr-3">{r.seniority}</td>
                      <td className="py-2.5 text-right font-semibold">
                        {currency === "INR"
                          ? `₹${inr.toLocaleString("en-IN")}/hr`
                          : `$${r.hourlyRateUsd.toLocaleString("en-US")}/hr`}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </div>
  );
}

/* =========================================================================
   7. Workflows View
   ========================================================================= */
export function WorkflowsView({ role, toast }: ViewCommonProps) {
  const [flows, setFlows] = useState([
    {
      id: "WF-01",
      name: "Conflict & NDA-2026 Verification Gate",
      trigger: "New cohort member assigned to Task Team 1",
      runs: 148,
      active: true,
    },
    {
      id: "WF-02",
      name: "Friday 3:00 PM IST Time Narrative Digest",
      trigger: "Weekly schedule · 2:30 PM IST",
      runs: 620,
      active: true,
    },
    {
      id: "WF-03",
      name: "Memo Template M-04 Citation Pre-Check",
      trigger: "Document uploaded to Review Queue",
      runs: 94,
      active: true,
    },
    {
      id: "WF-04",
      name: "State Bar Council 14-Day Renewal Notice",
      trigger: "Sanad or AIBE compliance renewal window approaching",
      runs: 37,
      active: false,
    },
  ]);

  if (role === "intern") {
    return <AccessNotice role={role} required="firm workflow automation rules" />;
  }

  const toggle = (id: string) => {
    setFlows((prev) =>
      prev.map((f) => {
        if (f.id !== id) return f;
        const next = !f.active;
        toast(`${f.name} ${next ? "enabled" : "paused"}`);
        return { ...f, active: next };
      })
    );
  };

  return (
    <div className="grid gap-3.5 pb-4 md:grid-cols-2">
      {flows.map((f) => (
        <article key={f.id} className="cb-pane flex flex-col justify-between gap-4 p-5">
          <div className="flex items-start justify-between gap-3">
            <div>
              <span className="cb-faint font-mono text-[11.5px] font-semibold">{f.id}</span>
              <h3 className="mt-1 text-[15.5px] font-bold tracking-[-0.015em]">{f.name}</h3>
              <p className="cb-muted mt-1 text-[13px]">Trigger: {f.trigger}</p>
            </div>
            <button
              type="button"
              onClick={() => toggle(f.id)}
              className={`cb-btn cb-btn-sm ${f.active ? "cb-btn-ink" : ""}`}
            >
              <Zap size={13} aria-hidden="true" />
              {f.active ? "Active" : "Paused"}
            </button>
          </div>
          <div className="flex items-center justify-between border-t border-[var(--cb-line)] pt-3 text-[12px] cb-faint">
            <span>{f.runs} executions (30d)</span>
            <button
              type="button"
              onClick={() => toast(`Triggered dry-run for ${f.id}`)}
              className="font-semibold text-[var(--cb-text)] hover:underline"
            >
              Run Check
            </button>
          </div>
        </article>
      ))}
    </div>
  );
}

/* =========================================================================
   8. Integrations View
   ========================================================================= */
export function IntegrationsView({ role, toast }: ViewCommonProps) {
  const [apps, setApps] = useState([
    { id: "imanage", name: "iManage Work 10", cat: "Document Vault", desc: "Client binders, Memo M-04 templates, and ethical-wall permissions.", connected: true },
    { id: "clio", name: "Practice Time & GST Ledger", cat: "Time & Billing", desc: "0.1h time narratives, INR/USD realization tracking, and trust retainers.", connected: true },
    { id: "scc", name: "SCC Online & Manupatra", cat: "Legal Research", desc: "Supreme Court, High Court, and Constitution Bench pinpoint validation.", connected: true },
    { id: "okta", name: "Firm SSO & Hardware MFA", cat: "Identity & Security", desc: "Day-1 token enrollment and role-based session enforcement.", connected: true },
    { id: "mca", name: "MCA21 & CCI Filing Desk", cat: "Corporate & Regulatory", desc: "RoC forms, Form I merger notices, and statutory challan sync.", connected: false },
    { id: "hris", name: "India Legal HR & KYC", cat: "People Operations", desc: "Bar Council sanad records, PAN/Aadhaar KYC, and leave sync.", connected: true },
  ]);

  if (role === "intern") {
    return <AccessNotice role={role} required="firm system integrations" />;
  }

  const connectedCount = apps.filter((a) => a.connected).length;
  const toggleApp = (id: string) => {
    setApps((prev) =>
      prev.map((a) => {
        if (a.id !== id) return a;
        const next = !a.connected;
        toast(`${a.name} ${next ? "connected" : "disconnected"}`);
        return { ...a, connected: next };
      })
    );
  };

  return (
    <div className="grid gap-4 pb-4">
      <div className="cb-pane flex flex-wrap items-center justify-between gap-3 p-4">
        <div>
          <p className="text-[14px] font-bold">
            {connectedCount} of {apps.length} practice systems connected
          </p>
          <p className="cb-faint text-[12.5px]">All security tokens audited under Doc #SEC-04</p>
        </div>
        <button
          type="button"
          onClick={() => toast("Synced all active practice connectors")}
          className="cb-btn cb-btn-ink cb-btn-sm"
        >
          Sync All
        </button>
      </div>

      <div className="grid gap-3.5 md:grid-cols-2 xl:grid-cols-3">
        {apps.map((a) => (
          <article key={a.id} className="cb-pane flex flex-col justify-between gap-4 p-5">
            <div>
              <div className="flex items-center justify-between gap-2">
                <span className="cb-well inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-semibold">
                  <Plug size={12} aria-hidden="true" />
                  {a.cat}
                </span>
                <span className="text-[11.5px] font-semibold cb-muted">
                  {a.connected ? "Connected" : "Not linked"}
                </span>
              </div>
              <h3 className="mt-3 text-[15.5px] font-bold">{a.name}</h3>
              <p className="cb-muted mt-1 text-[13px] leading-[1.45]">{a.desc}</p>
            </div>
            <button
              type="button"
              onClick={() => toggleApp(a.id)}
              className={`cb-btn cb-btn-sm w-full ${a.connected ? "" : "cb-btn-ink"}`}
            >
              {a.connected ? "Disconnect" : "Connect System"}
            </button>
          </article>
        ))}
      </div>
    </div>
  );
}

/* =========================================================================
   9. Dockets Board View (Role-scoped Kanban synced with Task Table)
   ========================================================================= */
export function DocketsView({
  tasks,
  onOpenTask,
  onAdvanceTask,
  onAskPhilco,
}: {
  tasks: DashboardTaskView[];
  onOpenTask: (id: string) => void;
  onAdvanceTask: (id: string) => void;
  onAskPhilco?: (prompt: string) => void;
}) {
  const columns: { id: string; title: string; statuses: TaskStatus[] }[] = [
    { id: "assigned", title: "Assigned", statuses: ["assigned"] },
    { id: "in_progress", title: "In Progress", statuses: ["in_progress"] },
    { id: "in_review", title: "In Review", statuses: ["in_review"] },
    { id: "completed", title: "Approved / Filed", statuses: ["approved", "filed"] },
  ];

  return (
    <div className="grid gap-3.5 pb-4 md:grid-cols-2 xl:grid-cols-4">
      {columns.map((col) => {
        const items = tasks.filter((t) => col.statuses.includes(t.status));
        return (
          <section key={col.id} className="cb-pane flex flex-col gap-2.5 p-3.5">
            <div className="flex items-center justify-between px-1">
              <h2 className="text-[13.5px] font-bold">{col.title}</h2>
              <span className="cb-well rounded-full px-2 py-0.5 text-[11.5px] font-semibold">
                {items.length}
              </span>
            </div>
            <div className="grid gap-2.5">
              {items.map((t) => (
                <article
                  key={t.id}
                  className="rounded-[14px] bg-[var(--cb-glass-2)] p-3.5 shadow-[inset_0_0_0_1px_var(--cb-line)]"
                >
                  <div className="flex items-center justify-between text-[11.5px] font-semibold cb-faint">
                    <span>{t.id}</span>
                    <span>{t.team}</span>
                  </div>
                  <button
                    type="button"
                    onClick={() => onOpenTask(t.id)}
                    className="mt-1.5 block text-left text-[14px] font-bold leading-[1.3] hover:underline"
                  >
                    {t.title}
                  </button>
                  <p className="cb-muted mt-1 text-[12px]">{t.matter ?? t.matterId ?? t.team}</p>
                  <div className="mt-3 flex items-center justify-between border-t border-[var(--cb-line)] pt-2.5 text-[11.5px]">
                    <span className="cb-faint">{t.due}</span>
                    <div className="flex items-center gap-2">
                      {onAskPhilco && (
                        <button
                          type="button"
                          onClick={() => onAskPhilco(`Walk me through ${t.id} (${t.title})`)}
                          className="font-semibold hover:underline"
                        >
                          Ask Philco
                        </button>
                      )}
                      {t.status !== "filed" && (
                        <button
                          type="button"
                          onClick={() => onAdvanceTask(t.id)}
                          className="inline-flex items-center gap-0.5 font-semibold hover:underline"
                        >
                          Advance
                          <ArrowRight size={11} aria-hidden="true" />
                        </button>
                      )}
                    </div>
                  </div>
                </article>
              ))}
              {!items.length && (
                <div className="rounded-[14px] border border-dashed border-[var(--cb-line-2)] p-4 text-center text-[12px] cb-faint">
                  No tasks in {col.title}
                </div>
              )}
            </div>
          </section>
        );
      })}
    </div>
  );
}

/* =========================================================================
   10. Handbook View (Live Search + Practice Articles + FAQ + Dataset Export)
   ========================================================================= */
export function HandbookView({
  role,
  toast,
  onAskPhilco,
  workspace,
  workspaceLoading,
  workspaceError,
  onRetryWorkspace,
}: ViewCommonProps) {
  const [query, setQuery] = useState("");
  const [openArticleId, setOpenArticleId] = useState<string>("HB-01");
  const [openFaqIdx, setOpenFaqIdx] = useState<number | null>(0);

  if (!workspace && (workspaceLoading || workspaceError)) {
    return (
      <WorkspaceStateBox
        loading={workspaceLoading}
        error={workspaceError}
        onRetry={onRetryWorkspace}
        label="handbook"
      />
    );
  }

  const articles = (workspace?.handbook ?? []).filter((a) => {
    const q = query.trim().toLowerCase();
    return (
      !q ||
      a.title.toLowerCase().includes(q) ||
      a.summary.toLowerCase().includes(q) ||
      a.category.toLowerCase().includes(q) ||
      a.steps.some((s) => s.toLowerCase().includes(q))
    );
  });

  const faqs = (workspace?.faqs ?? []).filter((f) => {
    const q = query.trim().toLowerCase();
    return !q || f.q.toLowerCase().includes(q) || f.a.toLowerCase().includes(q);
  });

  const sources = workspace?.metadata?.sources ?? [];

  return (
    <div className="grid gap-4 pb-4">
      <div className="cb-pane flex flex-wrap items-center justify-between gap-3 p-4 sm:p-5">
        <div className="relative min-w-[240px] flex-1 max-w-[460px]">
          <Search size={15} className="cb-faint pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2" aria-hidden="true" />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search practice guides, templates, NDA rules, or FAQs..."
            className="cb-input !h-10 !rounded-full !pl-10 text-[13.5px]"
          />
        </div>
        {role === "manager" && (
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => downloadLawFirmDataset(toast, role, workspace)}
              className="cb-btn cb-btn-ink cb-btn-sm"
            >
              <Download size={14} aria-hidden="true" />
              Download Workspace JSON
            </button>
          </div>
        )}
      </div>

      <div className="grid gap-4 lg:grid-cols-[1.35fr_1fr]">
        <section className="grid h-fit gap-3">
          {articles.map((a) => {
            const open = openArticleId === a.id;
            const readTimeLabel = typeof a.readTime === "number" ? `${a.readTime} min read` : a.readTime;
            return (
              <article key={a.id} className="cb-pane p-4 sm:p-5">
                <button
                  type="button"
                  onClick={() => setOpenArticleId(open ? "" : a.id)}
                  className="flex w-full items-start justify-between gap-3 text-left"
                >
                  <div>
                    <div className="flex items-center gap-2 text-[11.5px] font-semibold uppercase tracking-[0.04em] cb-faint">
                      <BookOpen size={13} aria-hidden="true" />
                      <span>{a.category}</span>
                      <span>·</span>
                      <span>{readTimeLabel}</span>
                    </div>
                    <h2 className="mt-1 text-[16px] font-bold tracking-[-0.015em]">{a.title}</h2>
                    <p className="cb-muted mt-1 text-[13.5px]">{a.summary}</p>
                  </div>
                  <ChevronDown
                    size={18}
                    className={`mt-1 flex-none transition-transform ${open ? "rotate-180" : ""}`}
                    aria-hidden="true"
                  />
                </button>

                {open && (
                  <div className="mt-4 border-t border-[var(--cb-line)] pt-3.5">
                    <ol className="m-0 grid list-decimal gap-2 pl-5 text-[13.5px] leading-[1.5]">
                      {a.steps.map((step, i) => (
                        <li key={i}>{step}</li>
                      ))}
                    </ol>
                    {onAskPhilco && (
                      <div className="mt-4 flex justify-end">
                        <button
                          type="button"
                          onClick={() => onAskPhilco(`Explain "${a.title}" in relation to my current tasks`)}
                          className="cb-btn cb-btn-sm"
                        >
                          <FileText size={13} aria-hidden="true" />
                          Ask Philco About This Guide
                        </button>
                      </div>
                    )}
                  </div>
                )}
              </article>
            );
          })}
          {!articles.length && (
            <div className="cb-pane p-6 text-center text-[13.5px] cb-muted">
              No handbook guides match “{query}” for your current clearance level.
            </div>
          )}
        </section>

        <section className="cb-pane grid h-fit gap-3 p-5">
          <h2 className="text-[16px] font-bold tracking-[-0.015em]">Frequently Asked Questions</h2>
          <div className="grid gap-2">
            {faqs.map((f, idx) => {
              const open = openFaqIdx === idx;
              return (
                <div
                  key={f.q}
                  className="rounded-[14px] bg-[var(--cb-glass-2)] p-3.5 shadow-[inset_0_0_0_1px_var(--cb-line)]"
                >
                  <button
                    type="button"
                    onClick={() => setOpenFaqIdx(open ? null : idx)}
                    className="flex w-full items-center justify-between gap-2 text-left text-[13.5px] font-semibold"
                  >
                    <span>{f.q}</span>
                    <ChevronDown
                      size={16}
                      className={`flex-none transition-transform ${open ? "rotate-180" : ""}`}
                      aria-hidden="true"
                    />
                  </button>
                  {open && (
                    <p className="cb-muted mt-2.5 border-t border-[var(--cb-line)] pt-2.5 text-[13px] leading-[1.5]">
                      {f.a}
                    </p>
                  )}
                </div>
              );
            })}
          </div>

          {sources.length > 0 && (
            <div className="mt-2 rounded-[14px] bg-[var(--cb-well)] p-3.5 text-[12.5px]">
              <p className="font-semibold">Benchmark Sources</p>
              <ul className="cb-muted mt-1 list-disc space-y-1 pl-4">
                {sources.map((src) => (
                  <li key={src}>{src}</li>
                ))}
              </ul>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
