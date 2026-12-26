import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ArrowRight,
  Lock,
  MessageSquare,
  RotateCcw,
  Search,
  ShieldCheck,
  TriangleAlert,
} from "lucide-react";
import {
  PHILCO_AUDIT_EVENT,
  type PhilcoAuditEntry,
  type UserRole,
} from "@/data/philcoTypes";
import { IS_API_MODE, philcoApi } from "@/services";

function formatShortAgo(ts: number): string {
  const diffMin = Math.max(0, Math.floor((Date.now() - ts) / 60000));
  if (diffMin < 1) return "just now";
  if (diffMin < 60) return `${diffMin}m ago`;
  const h = Math.floor(diffMin / 60);
  if (h < 24) return `${h}h ago`;
  const d = Math.floor(h / 24);
  return `${d}d ago`;
}

function useLiveAuditLog(enabled: boolean) {
  const [entries, setEntries] = useState<PhilcoAuditEntry[]>([]);
  const [loading, setLoading] = useState<boolean>(enabled);
  const [error, setError] = useState<string | null>(null);

  const sync = useCallback(async () => {
    if (!enabled) {
      setEntries([]);
      setLoading(false);
      setError(null);
      return;
    }
    setLoading(true);
    try {
      const items = await philcoApi.getAuditLog();
      setEntries(Array.isArray(items) ? items : []);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load audit log.");
    } finally {
      setLoading(false);
    }
  }, [enabled]);

  useEffect(() => {
    void sync();
    const onEvent = () => {
      void sync();
    };
    window.addEventListener(PHILCO_AUDIT_EVENT, onEvent);
    window.addEventListener("storage", onEvent);
    return () => {
      window.removeEventListener(PHILCO_AUDIT_EVENT, onEvent);
      window.removeEventListener("storage", onEvent);
    };
  }, [sync]);

  return { entries, loading, error, refresh: sync };
}

const ROLE_LABEL: Record<UserRole, string> = {
  manager: "Manager",
  hr: "HR",
  intern: "Intern",
};

export function PhilcoActivityPreview({
  onOpenFull,
}: {
  onOpenFull: () => void;
}) {
  const { entries, loading, error } = useLiveAuditLog(true);
  const blockedCount = entries.filter((e) => e.restricted).length;
  const internCount = entries.filter((e) => e.role === "intern").length;
  const hrCount = entries.filter((e) => e.role === "hr").length;

  return (
    <section
      aria-label="Philco Activity across roles"
      className="cb-pane col-span-12 p-5 max-sm:p-4"
    >
      <header className="mb-3.5 flex flex-wrap items-center justify-between gap-2.5">
        <div className="min-w-0">
          <h2 className="flex items-center gap-2 text-[15px] font-semibold">
            <ShieldCheck size={16} aria-hidden="true" />
            Philco Activity across Team
          </h2>
          <p className="cb-faint mt-0.5 text-[12px]">
            {loading
              ? "Loading audit activity..."
              : error
                ? error
                : `${entries.length} logged prompts · ${internCount} intern · ${hrCount} HR · ${blockedCount} restricted attempt${blockedCount === 1 ? "" : "s"}`}
          </p>
        </div>
        <button
          type="button"
          onClick={onOpenFull}
          className="cb-btn cb-btn-sm"
        >
          View all activity
          <ArrowRight size={14} aria-hidden="true" />
        </button>
      </header>

      {!loading && !error && entries.length === 0 && (
        <div className="cb-muted rounded-[14px] bg-[var(--cb-glass-2)] px-4 py-4 text-[12.5px]">
          No audit events recorded yet.
        </div>
      )}

      <div className="grid gap-2">
        {entries.slice(0, 4).map((e) => (
          <button
            key={e.id}
            type="button"
            onClick={onOpenFull}
            className="flex w-full min-w-0 flex-wrap items-center gap-x-3 gap-y-1 rounded-[14px] bg-[var(--cb-glass-2)] px-3.5 py-2.5 text-left shadow-[inset_0_0_0_1px_var(--cb-line)] transition-colors hover:bg-[var(--cb-glass-3)]"
          >
            <span className="cb-well shrink-0 rounded-full px-2 py-0.5 text-[11px] font-semibold">
              {ROLE_LABEL[e.role] ?? e.role}
            </span>
            <span className="min-w-0 flex-1 basis-[200px]">
              <b className="block truncate text-[13px] font-semibold">{e.query}</b>
              <small className="cb-faint block truncate text-[11.5px]">
                {e.userName} · {e.userEmail}
              </small>
            </span>
            {e.taskId && (
              <span className="cb-well shrink-0 rounded-md px-2 py-0.5 text-[11px] font-semibold">
                {e.taskId}
              </span>
            )}
            <span
              className={`inline-flex shrink-0 items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                e.restricted || e.flagged
                  ? "bg-[var(--cb-down-soft)] text-[var(--cb-down)]"
                  : "bg-[var(--cb-up-soft)] text-[var(--cb-up)]"
              }`}
            >
              {e.restricted && <Lock size={11} aria-hidden="true" />}
              {!e.restricted && e.flagged && <TriangleAlert size={11} aria-hidden="true" />}
              {e.restricted ? "Blocked" : e.flagged ? "Blocker" : "Cleared"}
            </span>
            <span className="cb-faint shrink-0 text-[11.5px]">
              {formatShortAgo(e.timestamp)}
            </span>
          </button>
        ))}
      </div>
    </section>
  );
}

export function PhilcoActivityView({
  role,
  toast,
  onAskPhilco,
}: {
  role: UserRole;
  toast: (msg: string) => void;
  onAskPhilco?: (prompt: string) => void;
}) {
  const { entries, loading, error, refresh } = useLiveAuditLog(role === "manager");
  const [roleFilter, setRoleFilter] = useState<"all" | UserRole>("all");
  const [statusFilter, setStatusFilter] = useState<"all" | "cleared" | "blocked">("all");
  const [query, setQuery] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return entries.filter((e) => {
      if (roleFilter !== "all" && e.role !== roleFilter) return false;
      if (statusFilter === "cleared" && e.restricted) return false;
      if (statusFilter === "blocked" && !e.restricted) return false;
      if (!q) return true;
      return (
        e.query.toLowerCase().includes(q) ||
        e.userName.toLowerCase().includes(q) ||
        e.userEmail.toLowerCase().includes(q) ||
        e.responseTitle.toLowerCase().includes(q) ||
        (e.taskId?.toLowerCase().includes(q) ?? false)
      );
    });
  }, [entries, roleFilter, statusFilter, query]);

  if (role !== "manager") {
    return (
      <div className="cb-pane grid place-items-center gap-2 px-6 py-16 text-center">
        <Lock size={22} className="cb-muted" aria-hidden="true" />
        <h2 className="text-[16px] font-bold">Manager Clearance Required</h2>
        <p className="cb-muted max-w-md text-[13.5px]">
          Only Managing Partners can inspect organization-wide Philco queries and blocked access attempts.
        </p>
      </div>
    );
  }

  const active = filtered.find((e) => e.id === selectedId) ?? filtered[0] ?? null;
  const internCount = entries.filter((e) => e.role === "intern").length;
  const hrCount = entries.filter((e) => e.role === "hr").length;
  const blockedCount = entries.filter((e) => e.restricted).length;

  return (
    <div className="grid gap-4 pb-6">
      <div className="grid grid-cols-2 gap-3.5 xl:grid-cols-4">
        <div className="cb-pane p-4">
          <p className="cb-muted text-[12px] font-semibold">Total Philco Queries</p>
          <p className="mt-1 text-[24px] font-bold tracking-[-0.02em]">{entries.length}</p>
          <p className="cb-faint mt-1 text-[12px]">Live synced across all logins</p>
        </div>
        <div className="cb-pane p-4">
          <p className="cb-muted text-[12px] font-semibold">Intern Usage</p>
          <p className="mt-1 text-[24px] font-bold tracking-[-0.02em]">{internCount}</p>
          <p className="cb-faint mt-1 text-[12px]">Task Team 1 lookups</p>
        </div>
        <div className="cb-pane p-4">
          <p className="cb-muted text-[12px] font-semibold">HR Usage</p>
          <p className="mt-1 text-[24px] font-bold tracking-[-0.02em]">{hrCount}</p>
          <p className="cb-faint mt-1 text-[12px]">Policy, onboarding &amp; Bar audits</p>
        </div>
        <div className="cb-pane p-4">
          <p className="cb-muted text-[12px] font-semibold">Blocked Attempts</p>
          <p className="mt-1 text-[24px] font-bold tracking-[-0.02em]">{blockedCount}</p>
          <p className="cb-faint mt-1 text-[12px]">Caught by RBAC ethical walls</p>
        </div>
      </div>

      <section className="cb-pane p-4">
        <div className="flex flex-wrap items-center gap-2.5">
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Filter by role">
            {(["all", "intern", "hr", "manager"] as const).map((r) => (
              <button
                key={r}
                type="button"
                aria-pressed={roleFilter === r}
                onClick={() => setRoleFilter(r)}
                className={`h-8 rounded-full px-3 text-[12.5px] font-semibold transition-colors ${
                  roleFilter === r
                    ? "bg-[var(--cb-pill)] text-[var(--cb-on-pill)]"
                    : "cb-muted bg-[var(--cb-glass-2)] shadow-[inset_0_0_0_1px_var(--cb-line)] hover:text-[var(--cb-text)]"
                }`}
              >
                {r === "all" ? "All roles" : ROLE_LABEL[r]}
              </button>
            ))}
          </div>

          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Filter by clearance">
            {(["all", "cleared", "blocked"] as const).map((s) => (
              <button
                key={s}
                type="button"
                aria-pressed={statusFilter === s}
                onClick={() => setStatusFilter(s)}
                className={`h-8 rounded-full px-3 text-[12.5px] font-semibold transition-colors ${
                  statusFilter === s
                    ? "bg-[var(--cb-pill)] text-[var(--cb-on-pill)]"
                    : "cb-muted bg-[var(--cb-glass-2)] shadow-[inset_0_0_0_1px_var(--cb-line)] hover:text-[var(--cb-text)]"
                }`}
              >
                {s === "all" ? "All statuses" : s === "cleared" ? "Cleared" : "Blocked"}
              </button>
            ))}
          </div>

          <label className="relative ml-auto min-w-[200px] flex-1 max-w-[300px]">
            <span className="sr-only">Search activity log</span>
            <Search size={15} className="cb-faint pointer-events-none absolute left-3 top-1/2 -translate-y-1/2" aria-hidden="true" />
            <input
              className="cb-input !h-9 !rounded-full !pl-9 text-[13px]"
              placeholder="Search user, task ID, or prompt..."
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </label>

          <button
            type="button"
            disabled={IS_API_MODE}
            title={IS_API_MODE ? "Audit log is append-only" : "Reset demo audit log"}
            className={`cb-btn cb-btn-sm ${IS_API_MODE ? "cursor-not-allowed opacity-50" : ""}`}
            onClick={() => {
              if (IS_API_MODE) return;
              void philcoApi
                .clearAuditLog()
                .then(() => {
                  toast("Audit log reset to baseline sample records");
                  void refresh();
                })
                .catch((err) =>
                  toast(err instanceof Error ? err.message : "Could not reset audit log")
                );
            }}
          >
            <RotateCcw size={13} aria-hidden="true" />
            {IS_API_MODE ? "Append-only" : "Reset demo log"}
          </button>
        </div>
      </section>

      {error && (
        <div role="alert" className="cb-pane border border-[var(--cb-down)] px-4 py-3 text-[13px] text-[var(--cb-down)]">
          {error}
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1.25fr)_minmax(0,0.85fr)]">
        <section className="cb-pane overflow-hidden">
          <div className="border-b border-[var(--cb-line)] px-4 py-3 text-[12.5px] font-semibold cb-muted">
            Recorded Philco Sessions ({filtered.length})
          </div>
          <div className="max-h-[480px] divide-y divide-[var(--cb-line)] overflow-y-auto">
            {loading ? (
              <div className="cb-muted px-4 py-12 text-center text-[13px]">
                Loading audit log...
              </div>
            ) : (
              filtered.map((e) => {
                const on = active?.id === e.id;
                return (
                  <button
                    key={e.id}
                    type="button"
                    onClick={() => setSelectedId(e.id)}
                    className={`flex w-full min-w-0 flex-col gap-1.5 px-4 py-3 text-left transition-colors ${
                      on ? "bg-[var(--cb-well)]" : "hover:bg-[var(--cb-surface-2)]"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex min-w-0 items-center gap-2">
                        <span className="cb-well shrink-0 rounded-full px-2 py-0.5 text-[10.5px] font-semibold">
                          {ROLE_LABEL[e.role] ?? e.role}
                        </span>
                        <b className="truncate text-[13px] font-semibold">{e.userName}</b>
                        <span className="cb-faint truncate text-[11.5px] max-sm:hidden">
                          {e.userEmail}
                        </span>
                      </div>
                      <span className="cb-faint shrink-0 text-[11px]">
                        {formatShortAgo(e.timestamp)}
                      </span>
                    </div>
                    <p className="truncate text-[13px]">{e.query}</p>
                    <div className="flex flex-wrap items-center gap-2">
                      <span
                        className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10.5px] font-semibold ${
                          e.restricted || e.flagged
                            ? "bg-[var(--cb-down-soft)] text-[var(--cb-down)]"
                            : "bg-[var(--cb-up-soft)] text-[var(--cb-up)]"
                        }`}
                      >
                        {e.restricted && <Lock size={10} aria-hidden="true" />}
                        {!e.restricted && e.flagged && <TriangleAlert size={10} aria-hidden="true" />}
                        {e.restricted ? "Blocked" : e.flagged ? "Blocker" : "Cleared"}
                      </span>
                      {e.taskId && (
                        <span className="cb-well rounded px-1.5 py-0.5 text-[10.5px] font-semibold">
                          {e.taskId}
                        </span>
                      )}
                      <span className="cb-faint truncate text-[11.5px]">
                        {e.responseTitle}
                      </span>
                    </div>
                  </button>
                );
              })
            )}
            {!loading && filtered.length === 0 && (
              <div className="cb-muted px-4 py-12 text-center text-[13px]">
                No Philco queries match the selected filters.
              </div>
            )}
          </div>
        </section>

        <section className="cb-pane flex flex-col gap-4 p-5">
          {active ? (
            <>
              <div className="flex items-start justify-between gap-3">
                <div>
                  <span className="cb-well inline-flex rounded-full px-2.5 py-0.5 text-[11px] font-semibold">
                    {ROLE_LABEL[active.role] ?? active.role} · {active.restricted ? "Blocked Attempt" : "Cleared Lookup"}
                  </span>
                  <h3 className="mt-2 text-[16px] font-bold tracking-[-0.015em]">
                    {active.responseTitle}
                  </h3>
                  <p className="cb-faint mt-0.5 text-[12px]">
                    Asked by {active.userName} ({active.userEmail}) · {formatShortAgo(active.timestamp)}
                  </p>
                </div>
              </div>

              <div className="rounded-[14px] bg-[var(--cb-glass-2)] p-3.5 shadow-[inset_0_0_0_1px_var(--cb-line)]">
                <p className="cb-faint text-[11px] font-semibold uppercase tracking-wider">
                  User Prompt
                </p>
                <p className="mt-1.5 text-[13.5px] font-medium leading-relaxed break-words [overflow-wrap:anywhere]">
                  {active.query}
                </p>
              </div>

              <div className="rounded-[14px] bg-[var(--cb-glass-2)] p-3.5 shadow-[inset_0_0_0_1px_var(--cb-line)]">
                <p className="cb-faint text-[11px] font-semibold uppercase tracking-wider">
                  Philco Response Summary
                </p>
                <p className="cb-muted mt-1.5 text-[13px] leading-relaxed break-words [overflow-wrap:anywhere]">
                  {active.responseSummary}
                </p>
              </div>

              {onAskPhilco && (
                <button
                  type="button"
                  className="cb-btn cb-btn-ink mt-auto self-start"
                  onClick={() =>
                    onAskPhilco(
                      active.taskId
                        ? `Give me complete details for ${active.taskId}`
                        : active.query
                    )
                  }
                >
                  <MessageSquare size={15} aria-hidden="true" />
                  Inspect in Philco
                </button>
              )}
            </>
          ) : (
            <div className="cb-muted grid flex-1 place-items-center py-12 text-center text-[13px]">
              Select a recorded interaction to inspect details.
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
