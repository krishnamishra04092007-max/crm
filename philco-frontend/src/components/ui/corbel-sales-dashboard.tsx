/* eslint-disable */
"use client";
/**
 * Corbel — Sales Analytics Dashboard, a free piece by Code and Chill.
 * Full Corbel app, every page: https://codeandchill.store/templates/corbel?utm_source=21st&utm_medium=code
 */

import {
  useCallback,
  useEffect,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ButtonHTMLAttributes,
  type CSSProperties,
  type FormEvent,
  type KeyboardEvent as ReactKeyboardEvent,
  type ReactNode,
  type RefObject,
} from "react";
import {
  AnimatePresence,
  MotionConfig,
  animate,
  motion,
  useMotionValue,
  useMotionValueEvent,
  useReducedMotion,
  useTransform,
} from "motion/react";
import {
  ArrowRight,
  ArrowUp,
  Bell,
  ChartColumn,
  Check,
  ChevronDown,
  CircleHelp,
  Clock,
  Download,
  Globe,
  Info,
  Kanban,
  LayoutGrid,
  Mail,
  MessageSquare,
  MessageSquareHeart,
  Moon,
  MoreHorizontal,
  Package,
  Plug,
  Plus,
  Search,
  Settings,
  ShieldCheck,
  Store,
  Sun,
  TriangleAlert,
  Users,
  X,
  Zap,
  type LucideIcon,
} from "lucide-react";
import {
  BriefingsView,
  ClientsView,
  DocketsView,
  HandbookView,
  IntegrationsView,
  MattersView,
  MessagesView,
  ReviewNotesView,
  UtilizationView,
  WorkflowsView,
} from "@/components/ui/law-firm-views";
import {
  PhilcoActivityPreview,
  PhilcoActivityView,
} from "@/components/ui/philco-activity-view";

/* =========================================================================
   Corbel: a sales dashboard for a shop that sells online and in store.
   Working views in one component: the Dashboard (count-ups, the sales
   gauge, monthly bars with a travelling lens, a visits heatmap and a donut)
   and Orders (a status-filtered queue with a fulfilment sheet). Settings
   works too (profile, appearance,
   store, notifications, team). Every other page of the template sits in
   the nav as a preview of what it holds. Light and dark, four palettes.
   ========================================================================= */

import {
  AUTH_SYNC_EVENT,
  formatMoneyAmount,
  getVisibleTasks,
  type AuthAccount,
  type BillingCurrency,
  type PracticeChannel,
  type TaskItem,
  type TaskStatus,
  type UserRole,
} from "@/data/philcoTypes";
import {
  IS_API_MODE,
  philcoApi,
  type BillingSummaryMonth,
  type PhilcoWorkspaceData,
} from "@/services";

export type CorbelPalette = "mono" | "pastel" | "ocean" | "sage";
export type CorbelTheme = "light" | "dark";

export interface CorbelDashboardProps {
  /** Workspace name in the top bar. */
  storeName?: string;
  /** The signed-in user; initials are taken from it. */
  ownerName?: string;
  /** Signed-in email displayed in Settings. */
  ownerEmail?: string;
  /** Signed-in role scoping visible tasks and practice data. */
  role?: UserRole;
  /** Launch Philco Copilot optionally pre-filled with a task prompt. */
  onAskPhilco?: (prompt: string) => void;
  /** Starting colour palette: black and white (the default), pastel, ocean or sage. Settings changes it afterwards. */
  palette?: CorbelPalette;
  /** Starting theme; the dock button and Settings switch it afterwards. */
  theme?: CorbelTheme;
  /** Notifies parent when the active sub-view changes (e.g. 'dashboard', 'orders', 'settings'). */
  onViewChange?: (view: string) => void;
  /** Optional initial view (used when restoring sessionStorage). */
  initialView?: string;
  /** External navigation request (e.g. clicking a resource chip in Philco Copilot). */
  requestedView?: { view: string; id: number } | null;
  /** External request to open a specific task sheet. */
  requestedOpenTask?: { id: string; tick: number } | null;
  /** External request to advance a task status from Philco Copilot. */
  advanceTaskRequest?: { id: string; tick: number } | null;
  /** Notifies parent whenever the live task list changes so Philco Copilot stays synced. */
  onTasksChange?: (tasks: TaskItem[]) => void;
  /** Notifies parent when the signed-in account is updated (e.g. after password change). */
  onAccountUpdate?: (account: AuthAccount) => void;
  className?: string;
}

/* ── motion vocabulary: things arrive fast and settle long ─────────────── */
const EXPO: [number, number, number, number] = [0.16, 1, 0.3, 1];
const IN_OUT: [number, number, number, number] = [0.65, 0, 0.35, 1];
/* calm: no overshoot anywhere */
const BACK: [number, number, number, number] = [0.22, 1, 0.36, 1];

/* ── formatters ─────────────────────────────────────────────────────────── */
const fmtMoney = (n: number, c: BillingCurrency) => formatMoneyAmount(n, c, false);
const fmtMoneyK = (n: number, c: BillingCurrency) => formatMoneyAmount(n, c, true);
const num = (n: number) => Math.round(n).toLocaleString("en-IN");
const pct = (n: number, d = 0) => `${(n * 100).toFixed(d)}%`;
const initialsOf = (name: string) =>
  name.replace(/&/g, "").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w.charAt(0).toUpperCase()).join("");
function relTime(min: number) {
  if (min < 1) return "just now";
  if (min < 60) return `${Math.round(min)} min ago`;
  if (min < 1440) return `${Math.round(min / 60)} h ago`;
  const d = Math.round(min / 1440);
  return d === 1 ? "yesterday" : `${d} days ago`;
}
/* the dashboard is pinned to one day, so every figure and date agrees */

/* ── the numbers behind the practice dashboard ──────────────────────────── */
type Scope = "all" | "online" | "store";
const SCOPES: { id: Scope; label: string }[] = [
  { id: "all", label: "All Practice" },
  { id: "online", label: "Litigation" },
  { id: "store", label: "Corporate" },
];
const YEAR = 2026;
const MONTH = 9;
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const REV: Record<"online" | "store", Record<"cur" | "prev", number[]>> = {
  online: {
    cur: [112, 134, 168, 141, 189, 254, 217, 196, 238, 261, 275, 312],
    prev: [84, 99, 121, 116, 142, 188, 164, 151, 179, 186, 213, 268],
  },
  store: {
    cur: [76, 81, 94, 99, 102, 131, 126, 118, 129, 134, 148, 186],
    prev: [69, 72, 88, 81, 96, 114, 109, 103, 112, 119, 136, 174],
  },
};
function revenue(scope: Scope, year: "cur" | "prev"): number[] {
  if (scope !== "all") return REV[scope][year].slice();
  return REV.online[year].map((v, i) => +(v + (REV.store[year][i] ?? 0)).toFixed(1));
}
function axisMax(s: Scope) {
  const top = Math.max(...revenue(s, "cur"), ...revenue(s, "prev")) * 1.04;
  const step = [50, 80, 100, 120, 140].find((st) => st * 4 >= top) ?? 140;
  return step * 4;
}
const MATTER_AVG: Record<Scope, number> = { all: 4200, online: 4800, store: 3500 };
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const DAYPARTS = ["12 AM – 8 AM", "8 AM – 12 PM", "12 PM – 4 PM", "4 PM – 12 AM"];
const DAYPART_SHORT = ["12–8a", "8a–12p", "12–4p", "4p–12a"];
const HEAT: Record<"online" | "store", number[][]> = {
  online: [
    [18, 16, 17, 19, 21, 12, 9],
    [52, 48, 56, 51, 47, 29, 18],
    [61, 59, 64, 72, 66, 38, 22],
    [89, 82, 96, 91, 77, 24, 19],
  ],
  store: [
    [8, 6, 7, 9, 11, 4, 2],
    [32, 34, 40, 38, 42, 19, 11],
    [48, 41, 54, 55, 48, 26, 14],
    [44, 39, 51, 48, 44, 15, 9],
  ],
};
const heat = (s: Scope) => (s !== "all" ? HEAT[s] : HEAT.online.map((r, i) => r.map((v, j) => v + (HEAT.store[i]?.[j] ?? 0))));
interface Split { label: string; value: number }
function visitSplit(s: Scope): { total: number; delta: number; label: string; parts: Split[] } {
  if (s === "store")
    return { total: 1526, delta: 0.048, label: "Corporate hours", parts: [{ label: "M&A & Diligence", value: 785 }, { label: "Contract Drafting", value: 492 }, { label: "Regulatory", value: 249 }] };
  if (s === "online")
    return { total: 2316, delta: 0.098, label: "Litigation hours", parts: [{ label: "Discovery & Review", value: 1240 }, { label: "Motions & Briefs", value: 716 }, { label: "Court Appearances", value: 360 }] };
  return { total: 3842, delta: 0.064, label: "Hours by practice", parts: [{ label: "Litigation", value: 2316 }, { label: "Corporate", value: 1124 }, { label: "Compliance & Filings", value: 402 }] };
}
const KPI: Record<Scope, { active: number; activeD: number; units: number; unitsD: number; conv: number; convD: number; score: number; scoreD: number; note: [string, string] }> = {
  all: { active: 248320, activeD: 0.142, units: 3842, unitsD: 0.064, conv: 0.948, convD: 0.012, score: 86, scoreD: 3, note: ["Ahead of target", "Litigation and Corporate realizations both outpaced prior month."] },
  online: { active: 161140, activeD: 0.186, units: 2316, unitsD: 0.098, conv: 0.939, convD: 0.009, score: 91, scoreD: 6, note: ["Litigation leading Q4", "Discovery turnaround and filing SLA improved after intake standardization."] },
  store: { active: 87180, activeD: 0.071, units: 1526, unitsD: 0.022, conv: 0.974, convD: 0.008, score: 74, scoreD: -2, note: ["Corporate slightly behind plan", "Cross-border diligence cycles extended two closing timelines."] },
};
const UNIT_TARGET: Record<Scope, number> = { all: 4400, online: 2600, store: 1800 };
const EQ: Record<Scope, number[]> = {
  all: [0.62, 0.71, 0.68, 0.82, 0.77, 0.88, 0.84, 0.92, 0.89, 0.95],
  online: [0.58, 0.68, 0.64, 0.79, 0.74, 0.84, 0.8, 0.88, 0.85, 0.94],
  store: [0.74, 0.8, 0.78, 0.88, 0.84, 0.92, 0.89, 0.95, 0.93, 0.98],
};
const fillY = (v: number, max: number) => (1 - Math.min(1, v / max)) * 100;

/* ── task table & practice workflow ─────────────────────────────────────── */
const FLOW: TaskStatus[] = ["assigned", "in_progress", "in_review", "approved", "filed"];
const STATUS_LABEL: Record<TaskStatus, string> = {
  assigned: "Assigned",
  in_progress: "In Progress",
  in_review: "In Review",
  approved: "Approved",
  filed: "Filed",
};
const STATUS_DOT: Record<TaskStatus, string> = {
  assigned: "var(--cb-warn)",
  in_progress: "var(--cb-primary)",
  in_review: "var(--cb-sea)",
  approved: "var(--cb-primary)",
  filed: "var(--cb-up)",
};
const PRACTICE_LABEL: Record<PracticeChannel, string> = {
  litigation: "Litigation",
  corporate: "Corporate",
  hr: "HR Ops",
};
interface TaskEvent { status: TaskStatus; ago: number; by: string }
interface TaskRecord extends TaskItem {
  history: TaskEvent[];
}
function seedTaskRecord(t: TaskItem): TaskRecord {
  const reach = Math.max(0, FLOW.indexOf(t.status));
  const placed = t.placedMinutesAgo ?? 60;
  const history: TaskEvent[] = FLOW.slice(0, reach + 1).map((s, i) => ({
    status: s,
    ago: Math.max(2, placed - i * (placed / (reach + 1.4))),
    by: i === 0 ? "Practice Intake" : i === 1 ? t.owner : t.reviewer,
  }));
  return { ...t, history };
}
const isOpenTask = (t: TaskRecord) => t.status === "assigned" || t.status === "in_progress" || t.status === "in_review";

interface Member { initials: string; name: string; hue: number }

/* ── notifications ──────────────────────────────────────────────────────── */
interface Notice { id: string; icon: LucideIcon; text: string; ago: number; scopes: UserRole[] }
const NOTICES: Notice[] = [
  { id: "n1", icon: Kanban, text: "T-103 Discovery Document Review Brief updated", ago: 22, scopes: ["manager", "intern"] },
  { id: "n2", icon: MessageSquare, text: "T-102 Confidentiality & NDA Filing awaiting check", ago: 12, scopes: ["manager", "hr", "intern"] },
  { id: "n3", icon: TriangleAlert, text: "HR-101 Bar Council & AIBE audit deadline Oct 30 IST", ago: 180, scopes: ["manager", "hr"] },
  { id: "n4", icon: Package, text: "T-202 Indus Bio Series C SHA Redline in review", ago: 300, scopes: ["manager"] },
];

/* =========================================================================
   Styles: tokens per palette and theme, the tiles, a few keyframes.
   ========================================================================= */
const STYLE = `
.cb{
  --cb-bg:#e6ecef;--cb-mesh-a:#bcd9f2;--cb-mesh-b:#bfe6d6;--cb-mesh-c:#f6cfc7;
  --cb-glass:rgba(255,255,255,.5);--cb-glass-2:rgba(255,255,255,.66);--cb-glass-3:rgba(255,255,255,.86);--cb-rim:rgba(255,255,255,.82);
  --cb-float:#fbfcfd;--cb-surface:#fbfcfd;--cb-surface-2:rgba(255,255,255,.55);
  --cb-well:rgba(20,32,42,.06);--cb-line:rgba(20,32,42,.09);--cb-line-2:rgba(20,32,42,.16);
  --cb-shadow:0 1px 0 rgba(255,255,255,.7) inset,0 24px 48px -30px rgba(28,60,82,.3);
  --cb-shadow-lift:0 1px 2px rgba(20,32,42,.05),0 14px 30px -16px rgba(28,60,82,.3);
  --cb-shadow-pop:0 24px 60px -18px rgba(20,40,56,.34),0 2px 6px rgba(20,40,56,.08);
  --cb-text:#14202a;--cb-muted:#4c5a65;--cb-faint:#5f6d78;
  --cb-primary:#2a6f9a;--cb-primary-2:#8ec3ea;--cb-primary-ink:#1d5578;--cb-primary-soft:#d6e8f5;
  --cb-pill:#14202a;--cb-on-pill:#f3f7f8;--cb-dock:#14202a;--cb-on-dock:#f3f7f8;
  --cb-sky:#a9d2f1;--cb-mint:#a7e1ca;--cb-coral:#f6b4a3;--cb-lemon:#f1e08f;
  --cb-ocean:#1f4d6a;--cb-oc-1:#a9d2f1;--cb-oc-2:#a7e1ca;--cb-oc-3:#f1e08f;--cb-sat:1;
  --cb-c1:#2a6f9a;--cb-c2:#8ec3ea;--cb-c3:#2f9a7e;--cb-c4:#df7659;--cb-c5:#cf9426;
  --cb-hatch:rgba(42,111,154,.22);--cb-hatch-bg:rgba(42,111,154,.05);
  --cb-heat-0:#e3ebef;--cb-heat-1:#cbe1f0;--cb-heat-2:#98c5e5;--cb-heat-3:#5a9bc8;--cb-heat-4:#2a6f9a;
  --cb-up:#22735c;--cb-up-soft:#d5eee4;--cb-down:#b1412a;--cb-down-soft:#f8e1da;
  --cb-warn:#85580a;--cb-warn-soft:#f5ead2;--cb-sea:#1b6e78;--cb-sea-soft:#d3ecee;
  --background:var(--cb-bg);--foreground:var(--cb-text);--muted-foreground:var(--cb-muted);--border:var(--cb-line);--card:var(--cb-float);
  color-scheme:light;color:var(--cb-text);background:var(--cb-bg);
  font-family:'Inter',-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;
  font-size:14px;font-weight:500;line-height:1.45;font-variant-numeric:tabular-nums;-webkit-font-smoothing:antialiased;
}
.cb[data-theme="dark"]{
  --cb-bg:#0c1216;--cb-mesh-a:rgba(70,140,200,.32);--cb-mesh-b:rgba(46,160,128,.24);--cb-mesh-c:rgba(230,120,95,.15);
  --cb-glass:rgba(255,255,255,.05);--cb-glass-2:rgba(255,255,255,.085);--cb-glass-3:#1d272e;--cb-rim:rgba(255,255,255,.075);
  --cb-float:#1a242b;--cb-surface:#172129;--cb-surface-2:rgba(255,255,255,.06);
  --cb-well:rgba(255,255,255,.065);--cb-line:rgba(255,255,255,.085);--cb-line-2:rgba(255,255,255,.16);
  --cb-shadow:0 1px 0 rgba(255,255,255,.05) inset,0 24px 48px -30px rgba(0,0,0,.7);
  --cb-shadow-lift:0 1px 2px rgba(0,0,0,.3),0 14px 32px -16px rgba(0,0,0,.75);
  --cb-shadow-pop:0 24px 60px -18px rgba(0,0,0,.7),0 0 0 1px rgba(255,255,255,.08);
  --cb-text:#e8eef1;--cb-muted:#a7b3bb;--cb-faint:#8d9aa3;
  --cb-primary:#79b6e3;--cb-primary-2:#a9d2f1;--cb-primary-ink:#a9d2f1;--cb-primary-soft:rgba(121,182,227,.15);
  --cb-pill:#e8eef1;--cb-on-pill:#0f171c;--cb-dock:rgba(255,255,255,.08);--cb-on-dock:#e8eef1;--cb-ocean:#24597a;
  --cb-c1:#79b6e3;--cb-c2:#b8daf3;--cb-c3:#5fcaa8;--cb-c4:#f09a82;--cb-c5:#e7b552;
  --cb-hatch:rgba(140,195,235,.26);--cb-hatch-bg:rgba(140,195,235,.06);
  --cb-heat-0:#172128;--cb-heat-1:#1d3a50;--cb-heat-2:#27597b;--cb-heat-3:#3e83b4;--cb-heat-4:#8ec3ea;
  --cb-up:#6fd3b0;--cb-up-soft:rgba(111,211,176,.13);--cb-down:#f2937c;--cb-down-soft:rgba(242,147,124,.13);
  --cb-warn:#e8bd62;--cb-warn-soft:rgba(232,189,98,.13);--cb-sea:#6ccbd3;--cb-sea-soft:rgba(108,203,211,.13);
  color-scheme:dark;
}
.cb[data-palette="mono"]{
  --cb-bg:#fafafa;--cb-mesh-a:#f5f5f5;--cb-mesh-b:#fafafa;--cb-mesh-c:#f0f0f0;
  --cb-glass:#ffffff;--cb-glass-2:#f5f5f5;--cb-glass-3:#e5e5e5;--cb-rim:rgba(0,0,0,.1);
  --cb-float:#ffffff;--cb-surface:#ffffff;--cb-surface-2:#f7f7f7;
  --cb-well:rgba(0,0,0,.06);--cb-line:rgba(0,0,0,.09);--cb-line-2:rgba(0,0,0,.16);
  --cb-shadow:0 1px 2px rgba(0,0,0,.04);
  --cb-shadow-lift:0 4px 12px rgba(0,0,0,.06);
  --cb-shadow-pop:0 12px 32px rgba(0,0,0,.12),0 0 0 1px rgba(0,0,0,.08);
  --cb-text:#000000;--cb-muted:#525252;--cb-faint:#666666;
  --cb-primary:#000000;--cb-primary-2:#a3a3a3;--cb-primary-ink:#000000;--cb-primary-soft:#e5e5e5;
  --cb-pill:#000000;--cb-on-pill:#ffffff;--cb-dock:#000000;--cb-on-dock:#ffffff;
  --cb-sky:#000000;--cb-mint:#ffffff;--cb-lemon:#f0f0f0;--cb-coral:#e5e5e5;
  --cb-ocean:#000000;--cb-oc-1:#ffffff;--cb-oc-2:#a3a3a3;--cb-oc-3:#d4d4d4;
  --cb-c1:#000000;--cb-c2:#a3a3a3;--cb-c3:#525252;--cb-c4:#737373;--cb-c5:#d4d4d4;
  --cb-hatch:rgba(0,0,0,.16);--cb-hatch-bg:rgba(0,0,0,.03);
  --cb-heat-0:#f0f0f0;--cb-heat-1:#d4d4d4;--cb-heat-2:#a3a3a3;--cb-heat-3:#525252;--cb-heat-4:#000000;
  --cb-up:#166534;--cb-up-soft:#dcfce7;--cb-down:#991b1b;--cb-down-soft:#fee2e2;
  --cb-warn:#92400e;--cb-warn-soft:#fef3c7;
  --cb-sea:#404040;--cb-sea-soft:#e5e5e5;--cb-sat:0;
}
.cb[data-palette="mono"][data-theme="dark"]{
  --cb-bg:#000000;--cb-mesh-a:rgba(255,255,255,.04);--cb-mesh-b:rgba(255,255,255,.02);--cb-mesh-c:rgba(255,255,255,.03);
  --cb-glass:#0a0a0a;--cb-glass-2:#141414;--cb-glass-3:#222222;--cb-rim:rgba(255,255,255,.12);
  --cb-float:#111111;--cb-surface:#0a0a0a;--cb-surface-2:rgba(255,255,255,.04);
  --cb-well:rgba(255,255,255,.08);--cb-line:rgba(255,255,255,.1);--cb-line-2:rgba(255,255,255,.18);
  --cb-shadow:none;
  --cb-shadow-lift:0 8px 24px rgba(0,0,0,.6);
  --cb-shadow-pop:0 16px 40px rgba(0,0,0,.75),0 0 0 1px rgba(255,255,255,.14);
  --cb-text:#ffffff;--cb-muted:#b3b3b3;--cb-faint:#999999;
  --cb-primary:#ffffff;--cb-primary-2:#737373;--cb-primary-ink:#ffffff;--cb-primary-soft:rgba(255,255,255,.12);
  --cb-pill:#ffffff;--cb-on-pill:#000000;--cb-dock:#141414;--cb-on-dock:#ffffff;
  --cb-sky:#f5f5f5;--cb-mint:#e5e5e5;--cb-lemon:#d4d4d4;--cb-coral:#c4c4c4;--cb-ocean:#141414;
  --cb-c1:#ffffff;--cb-c2:#737373;--cb-c3:#b3b3b3;--cb-c4:#8a8a8a;--cb-c5:#d4d4d4;
  --cb-hatch:rgba(255,255,255,.22);--cb-hatch-bg:rgba(255,255,255,.04);
  --cb-heat-0:#141414;--cb-heat-1:#2e2e2e;--cb-heat-2:#525252;--cb-heat-3:#a3a3a3;--cb-heat-4:#ffffff;
  --cb-up:#86efac;--cb-up-soft:rgba(134,239,172,.14);--cb-down:#fca5a5;--cb-down-soft:rgba(252,165,165,.14);
  --cb-warn:#fcd34d;--cb-warn-soft:rgba(252,211,77,.14);
  --cb-sea:#d4d4d4;--cb-sea-soft:rgba(255,255,255,.12);
}
@layer components{
.cb *,.cb *::before,.cb *::after{box-sizing:border-box}
.cb button{cursor:pointer}
.cb :focus-visible{outline:2px solid var(--cb-text);outline-offset:2px}
.cb ::selection{background:var(--cb-pill);color:var(--cb-on-pill)}
.cb-muted{color:var(--cb-muted)}.cb-faint{color:var(--cb-faint)}
.cb-pane{position:relative;min-width:0;border-radius:12px;background:var(--cb-glass);box-shadow:inset 0 0 0 1px var(--cb-rim),var(--cb-shadow)}
.cb-float{background:var(--cb-float);box-shadow:var(--cb-shadow-pop),inset 0 0 0 1px var(--cb-line)}
.cb-well{background:var(--cb-well)}
.cb-btn{display:inline-flex;align-items:center;justify-content:center;gap:7px;height:38px;padding:0 15px;border-radius:8px;background:var(--cb-glass-2);box-shadow:inset 0 0 0 1px var(--cb-line-2);font-weight:600;font-size:13px;white-space:nowrap;transition:background-color .2s,color .2s}
.cb-btn:hover{background:var(--cb-glass-3)}
.cb-btn-ink{background:var(--cb-pill);color:var(--cb-on-pill);box-shadow:none}
.cb-btn-ink:hover{background:color-mix(in srgb,var(--cb-pill) 84%,var(--cb-primary))}
.cb-btn-ghost{background:transparent;box-shadow:none;color:var(--cb-muted)}
.cb-btn-ghost:hover{background:var(--cb-well);color:var(--cb-text)}
.cb-btn-sm{height:32px;padding:0 12px;font-size:12.5px}
.cb-input{width:100%;height:38px;padding:0 12px;border:0;border-radius:8px;background:var(--cb-glass-2);box-shadow:inset 0 0 0 1px var(--cb-line-2);color:var(--cb-text);font:inherit;transition:box-shadow .2s}
.cb-input::placeholder{color:var(--cb-faint)}
.cb-input:focus{outline:none;box-shadow:inset 0 0 0 1.5px var(--cb-text)}
.cb-av{display:inline-grid;place-items:center;flex:none;border-radius:50%;font-weight:700;letter-spacing:.02em;
  background:hsl(var(--h) calc(62% * var(--cb-sat)) 88%);color:hsl(var(--h) calc(45% * var(--cb-sat)) 24%)}
.cb[data-theme="dark"] .cb-av{background:hsl(var(--h) calc(32% * var(--cb-sat)) 28%);color:hsl(var(--h) calc(80% * var(--cb-sat)) 88%)}
.cb-thumb{display:inline-grid;place-items:center;flex:none;font-weight:700;
  background:hsl(var(--h) calc(52% * var(--cb-sat)) 85%);color:hsl(var(--h) calc(42% * var(--cb-sat)) 24%)}
.cb[data-theme="dark"] .cb-thumb{background:hsl(var(--h) calc(30% * var(--cb-sat)) 28%);color:hsl(var(--h) calc(75% * var(--cb-sat)) 88%)}
.cb-delta{display:inline-flex;align-items:center;gap:2px;height:20px;padding:0 7px 0 5px;border-radius:999px;background:var(--cb-up-soft);color:var(--cb-up);font-size:11px;font-weight:700}
.cb-delta.is-down{background:var(--cb-down-soft);color:var(--cb-down)}
.cb-delta.is-down svg{transform:rotate(180deg)}
/* KPI tiles: uniform flat architectural cards matching the workspace palette */
.cb-tile{
  background:var(--cb-glass);
  color:var(--cb-text);
  border-radius:12px;
  box-shadow:inset 0 0 0 1px var(--cb-rim),var(--cb-shadow);
}
.cb-sky,.cb-mint,.cb-lemon,.cb-coral{background:var(--cb-glass)}
.cb-ocean{
  --cb-text:#ffffff;--cb-muted:rgba(255,255,255,.78);--cb-faint:rgba(255,255,255,.7);
  --cb-well:rgba(255,255,255,.14);--cb-line:rgba(255,255,255,.16);--cb-line-2:rgba(255,255,255,.26);
  --cb-surface:var(--cb-ocean);--cb-up:#86efac;--cb-up-soft:rgba(134,239,172,.16);--cb-down:#fca5a5;--cb-down-soft:rgba(252,165,165,.16);
  --cb-primary:#ffffff;--cb-primary-ink:#ffffff;--cb-c1:var(--cb-oc-1);--cb-c2:var(--cb-oc-2);--cb-c4:var(--cb-oc-3);--cb-rim:rgba(255,255,255,.14);
  background:var(--cb-ocean);color:var(--cb-text);border-radius:12px;box-shadow:inset 0 0 0 1px var(--cb-rim);
}
.cb-hatch{background:repeating-linear-gradient(-45deg,var(--cb-hatch) 0 2px,transparent 2px 7px),var(--cb-hatch-bg)}
.cb-hatch-fc{border:1.5px dashed color-mix(in srgb,var(--cb-primary) 50%,transparent);background:repeating-linear-gradient(-45deg,color-mix(in srgb,var(--cb-hatch) 55%,transparent) 0 2px,transparent 2px 7px)}
.cb-lens{background:linear-gradient(180deg,var(--cb-primary-2),var(--cb-primary) 40%,var(--cb-primary-ink));box-shadow:inset 0 1px 0 rgba(255,255,255,.35)}
.cb-lens.is-fc{background:repeating-linear-gradient(-45deg,rgba(255,255,255,.28) 0 2px,transparent 2px 7px),linear-gradient(180deg,var(--cb-primary-2),var(--cb-primary))}
.cb-tip{background:var(--cb-pill);color:var(--cb-on-pill);box-shadow:var(--cb-shadow-pop)}
.cb-tip .is-up{color:#86efac}.cb-tip .is-down{color:#fca5a5}
.cb[data-theme="dark"] .cb-tip .is-up{color:#166534}.cb[data-theme="dark"] .cb-tip .is-down{color:#991b1b}
.cb-mesh i{position:absolute;border-radius:50%;filter:blur(60px);opacity:.95}
.cb-mesh i:nth-child(1){width:62vmax;height:62vmax;left:-18vmax;top:-24vmax;background:radial-gradient(closest-side,var(--cb-mesh-a),transparent);animation:cb-drift-a 26s ease-in-out infinite alternate}
.cb-mesh i:nth-child(2){width:70vmax;height:70vmax;right:-24vmax;bottom:-30vmax;background:radial-gradient(closest-side,var(--cb-mesh-b),transparent);animation:cb-drift-b 32s ease-in-out infinite alternate}
.cb-mesh i:nth-child(3){width:46vmax;height:46vmax;right:8vmax;top:-16vmax;background:radial-gradient(closest-side,var(--cb-mesh-c),transparent);animation:cb-drift-c 22s ease-in-out infinite alternate}
@keyframes cb-drift-a{to{transform:translate3d(8vmax,6vmax,0) scale(1.08)}}
@keyframes cb-drift-b{to{transform:translate3d(-7vmax,-5vmax,0) scale(1.1)}}
@keyframes cb-drift-c{to{transform:translate3d(-6vmax,7vmax,0) scale(.92)}}
.cb-ping::after{content:'';position:absolute;inset:-4px;border-radius:50%;border:1.5px solid currentColor;opacity:0;animation:cb-ping 2.2s cubic-bezier(.2,.6,.3,1) infinite}
@keyframes cb-ping{0%{transform:scale(.4);opacity:.9}80%,100%{transform:scale(1.5);opacity:0}}
.cb-dock-btn{position:relative;display:grid;place-items:center;width:44px;height:44px;border-radius:50%;opacity:.74;transition:opacity .2s,background-color .2s}
.cb-dock-btn:hover,.cb-dock-btn:focus-visible,.cb-dock-btn[aria-current="page"],.cb-dock-btn[aria-expanded="true"]{opacity:1;background:rgba(255,255,255,.13)}
.cb-dock-btn:focus-visible{outline-color:var(--cb-on-dock)}
.cb-dock-btn[aria-current="page"]::after{content:'';position:absolute;right:3px;top:50%;width:5px;height:5px;margin-top:-2.5px;border-radius:50%;background:var(--cb-mint)}
.cb[data-palette="mono"]:not([data-theme="dark"]) .cb-dock-btn[aria-current="page"]::after{background:#fff}
.cb-tipr{position:absolute;left:calc(100% + 14px);top:50%;translate:0 -50%;padding:6px 10px;border-radius:10px;background:var(--cb-float);color:var(--cb-text);box-shadow:var(--cb-shadow-pop);font-size:12.5px;font-weight:600;white-space:nowrap;pointer-events:none;opacity:0;transition:opacity .18s}
.cb-dock-btn:hover .cb-tipr,.cb-dock-btn:focus-visible .cb-tipr{opacity:1}
@media (max-width:1023.98px){
  .cb-dock-btn[aria-current="page"]::after{right:auto;left:50%;top:auto;bottom:3px;margin:0 0 0 -2.5px}
  .cb-tipr{display:none}
}
.cb-scroll{scrollbar-width:thin;scrollbar-color:var(--cb-line-2) transparent}
.cb-noscroll{scrollbar-width:none}.cb-noscroll::-webkit-scrollbar{display:none}
.cb-fade-x{-webkit-mask-image:linear-gradient(90deg,transparent,#000 14px,#000 calc(100% - 14px),transparent);mask-image:linear-gradient(90deg,transparent,#000 14px,#000 calc(100% - 14px),transparent)}
.cb-row{transition:background-color .15s}
.cb-row:hover{background:var(--cb-surface-2)}
.cb-dock-btn[data-on="true"]{opacity:1;background:rgba(255,255,255,.13)}
.cb-dock-btn[data-on="true"]::after{content:'';position:absolute;left:50%;bottom:3px;width:5px;height:5px;margin-left:-2.5px;border-radius:50%;background:var(--cb-mint)}
.cb[data-palette="mono"]:not([data-theme="dark"]) .cb-dock-btn[data-on="true"]::after{background:#fff}
@media (prefers-reduced-motion:reduce){.cb-mesh i,.cb-ping::after{animation:none}}
}
::view-transition-old(root),::view-transition-new(root){animation:none;mix-blend-mode:normal}
`;

/* =========================================================================
   Small pieces
   ========================================================================= */
function Logo({ className = "" }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} aria-hidden="true">
      <path d="M4.5 3.5h15v4.2h-4.6v4.4h-4.4v4.4H6.6v4h-2.1z" fill="currentColor" />
    </svg>
  );
}

function Avatar({ m, size = 36, ring = false }: { m: Member; size?: number; ring?: boolean }) {
  return (
    <span
      className="cb-av"
      style={{ ["--h" as string]: String(m.hue), width: size, height: size, fontSize: size <= 28 ? 11 : 12, boxShadow: ring ? "0 0 0 2px var(--cb-bg)" : undefined } as CSSProperties}
      aria-hidden="true"
    >
      {m.initials}
    </span>
  );
}

/** A figure that counts to its value, through a formatter, from where it is. */
function Count({ value, format, duration = 1.2, delay = 0, className }: { value: number; format: (n: number) => string; duration?: number; delay?: number; className?: string }) {
  const reduce = useReducedMotion();
  const mv = useMotionValue(0);
  const text = useTransform(mv, (v) => format(v));
  useEffect(() => {
    if (reduce) { mv.set(value); return; }
    const c = animate(mv, value, { duration, delay, ease: [0.33, 1, 0.68, 1] });
    return () => c.stop();
  }, [value, duration, delay, reduce, mv]);
  return <motion.span className={className}>{text}</motion.span>;
}

function Delta({ v, points = false }: { v: number; points?: boolean }) {
  const down = v < 0;
  const txt = points ? `${Math.abs(v * 100).toFixed(1)} pt` : `${Math.abs(v * 100).toFixed(1)}%`;
  return (
    <span className={`cb-delta ${down ? "is-down" : ""}`}>
      <ArrowUp size={12} strokeWidth={2.4} aria-hidden="true" />
      <span className="sr-only">{down ? "down " : "up "}</span>
      {txt}
    </span>
  );
}

function InfoDot({ text }: { text: string }) {
  return (
    <span className="cb-faint inline-grid place-items-center rounded-full" tabIndex={0} role="note" aria-label={text} title={text}>
      <Info size={14} aria-hidden="true" />
    </span>
  );
}

/** Equal-column segmented control: the pill only ever moves on x. */
function Segmented<T extends string>({ items, value, onChange, label, small = false, tabs = false, counts }: {
  items: { id: T; label: string }[]; value: T; onChange: (v: T) => void; label: string; small?: boolean; tabs?: boolean; counts?: Partial<Record<T, number>>;
}) {
  const i = Math.max(0, items.findIndex((x) => x.id === value));
  const onKey = (e: ReactKeyboardEvent<HTMLDivElement>) => {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
    e.preventDefault();
    const n = (i + (e.key === "ArrowRight" ? 1 : items.length - 1)) % items.length;
    const next = items[n];
    if (!next) return;
    onChange(next.id);
    const btn = e.currentTarget.querySelectorAll("button")[n];
    btn?.focus();
  };
  return (
    <div
      role={tabs ? "tablist" : "group"}
      aria-label={label}
      onKeyDown={onKey}
      className="cb-well relative inline-grid auto-cols-fr grid-flow-col rounded-full p-[3px]"
    >
      <span className="pointer-events-none absolute inset-y-[3px] left-[3px]" style={{ width: `calc((100% - 6px) / ${items.length})` }} aria-hidden="true">
        <motion.span
          className="block h-full rounded-full bg-[var(--cb-glass-3)] shadow-[0_2px_8px_rgba(20,40,56,.1)] [.cb[data-theme=dark]_&]:bg-white/15"
          initial={false}
          animate={{ x: `${i * 100}%` }}
          transition={{ duration: 0.5, ease: EXPO }}
        />
      </span>
      {items.map((it) => {
        const on = it.id === value;
        const n = counts?.[it.id];
        return (
          <button
            key={it.id}
            type="button"
            role={tabs ? "tab" : undefined}
            aria-selected={tabs ? on : undefined}
            aria-pressed={tabs ? undefined : on}
            tabIndex={tabs && !on ? -1 : 0}
            onClick={() => onChange(it.id)}
            className={`relative z-[1] inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-full font-semibold transition-colors ${small ? "h-7 px-[11px] text-xs" : "h-8 px-3.5 text-[12.5px]"} ${on ? "" : "cb-muted hover:text-[var(--cb-text)]"}`}
          >
            {it.label}
            {n !== undefined && (
              <span className={`min-w-5 rounded-full px-1.5 text-center text-[11px] font-semibold leading-[18px] transition-colors ${on ? "bg-[var(--cb-primary-soft)] text-[var(--cb-primary-ink)]" : "cb-well cb-faint"}`}>{n}</span>
            )}
          </button>
        );
      })}
    </div>
  );
}

interface PillItem<T extends string> {
  id: T;
  label: string;
  count?: number;
  locked?: boolean;
  trail?: ReactNode;
  attrs?: ButtonHTMLAttributes<HTMLButtonElement>;
  current?: boolean;
  sr?: string;
}

function PillTabs<T extends string>({ items, value, onSelect, label, variant }: {
  items: PillItem<T>[]; value: T | null; onSelect: (v: T) => void; label: string; variant: "ink" | "glass";
}) {
  const track = useRef<HTMLDivElement>(null);
  const l = useMotionValue(0);
  const r = useMotionValue(0);
  const t = useMotionValue(0);
  const b = useMotionValue(0);
  const op = useMotionValue(0);
  const clip = useTransform([l, r, t, b], ([a, c, d, e]) => `inset(${d}px ${c}px ${e}px ${a}px round 999px)`);
  const prev = useRef<[number, number] | null>(null);
  const reduce = useReducedMotion();
  const place = useCallback((animated: boolean) => {
    const box = track.current;
    if (!box) return;
    const el = value ? box.querySelector<HTMLElement>(`[data-tab="${value}"]`) : null;
    if (!el || !el.offsetWidth) { animate(op, 0, { duration: 0.2 }); prev.current = null; return; }
    const W = box.scrollWidth, H = box.offsetHeight;
    const L0 = el.offsetLeft, R0 = W - (el.offsetLeft + el.offsetWidth);
    t.set(el.offsetTop); b.set(H - (el.offsetTop + el.offsetHeight));
    const p = prev.current;
    prev.current = [L0, R0];
    if (!animated || reduce || !p) { l.set(L0); r.set(R0); animate(op, 1, { duration: p || !animated ? 0 : 0.25 }); return; }
    animate(op, 1, { duration: 0.2 });
    const right = L0 > p[0];
    animate(l, L0, { duration: right ? 0.55 : 0.36, ease: right ? IN_OUT : [0.22, 1, 0.36, 1] });
    animate(r, R0, { duration: right ? 0.36 : 0.55, ease: right ? [0.22, 1, 0.36, 1] : IN_OUT });
  }, [value, reduce, l, r, t, b, op]);
  const itemsKey = items.map((it) => `${it.id}:${it.count ?? ""}`).join("|");
  useLayoutEffect(() => { place(true); }, [place]);
  useLayoutEffect(() => { place(false); }, [itemsKey, place]);
  useEffect(() => {
    const box = track.current;
    if (!box) return;
    const ro = new ResizeObserver(() => place(false));
    ro.observe(box);
    return () => ro.disconnect();
  }, [place]);
  const ink = variant === "ink";
  const labelRow = (copy: boolean) =>
    items.map((it) => {
      const on = it.id === value;
      const inner = (
        <>
          {it.label}
          {it.count ? (
            <span className={`min-w-5 rounded-full px-1.5 text-center text-[11px] font-bold leading-4 ${copy ? (ink ? "bg-white/20 [.cb[data-theme=dark]_&]:bg-black/15" : "cb-well") : "cb-well"}`}>{it.count}</span>
          ) : null}
          {it.trail}
          {!copy && it.sr ? <span className="sr-only">{it.sr}</span> : null}
        </>
      );
      const cls = `inline-flex items-center gap-1.5 whitespace-nowrap rounded-full font-semibold ${ink ? "px-4 py-2.5 text-[13.5px]" : "px-[15px] py-2 text-[13.5px]"}`;
      return copy ? (
        <span key={it.id} className={cls}>{inner}</span>
      ) : (
        <button
          key={it.id}
          type="button"
          data-tab={it.id}
          aria-current={(it.current ?? on) ? "page" : undefined}
          {...it.attrs}
          onClick={() => onSelect(it.id)}
          className={`${cls} relative z-[1] transition-colors ${ink ? (on ? "" : "hover:bg-[var(--cb-well)]") : on ? "" : "cb-muted hover:text-[var(--cb-text)]"}`}
        >
          {inner}
        </button>
      );
    });
  return (
    <nav aria-label={label} className={`cb-noscroll min-w-0 max-w-full overflow-x-auto rounded-full ${ink ? "bg-[var(--cb-glass)] shadow-[inset_0_0_0_1px_var(--cb-rim)]" : "bg-[var(--cb-glass)] shadow-[inset_0_0_0_1px_var(--cb-rim),var(--cb-shadow)] backdrop-blur-md"}`}>
      <div ref={track} className="relative flex w-max gap-0.5 p-1">
        {labelRow(false)}
        <motion.span
          aria-hidden="true"
          className={`pointer-events-none absolute inset-0 z-[2] flex gap-0.5 p-1 ${ink ? "bg-[var(--cb-pill)] text-[var(--cb-on-pill)]" : "bg-[var(--cb-glass-3)] [.cb[data-theme=dark]_&]:bg-white/15"}`}
          style={{ clipPath: clip, opacity: op }}
        >
          {labelRow(true)}
        </motion.span>
      </div>
    </nav>
  );
}

/** Letters ride up out of a per-word mask. */
function RiseTitle({ text }: { text: string }) {
  const words = text.split(" ");
  let n = 0;
  return (
    <h1 aria-label={text} className="whitespace-nowrap text-[28px] font-semibold leading-[1.04] tracking-[-0.025em] lg:text-[clamp(28px,2.4vw,38px)]">
      {words.map((w, wi) => (
        <span key={`${text}-${wi}`} aria-hidden="true">
          <span className="inline-block overflow-hidden pb-[.08em] align-top -mb-[.08em]">
            {[...w].map((c, ci) => {
              const d = n++ * 0.02;
              return (
                <motion.span key={ci} className="inline-block" initial={{ y: "110%" }} animate={{ y: 0 }} transition={{ duration: 0.8, ease: EXPO, delay: d }}>
                  {c}
                </motion.span>
              );
            })}
          </span>
          {wi < words.length - 1 ? " " : null}
        </span>
      ))}
    </h1>
  );
}

/** A card landing in reading order: up, a touch of scale, settle. */
function Land({ i = 0, className = "", children, as = "section", label }: { i?: number; className?: string; children: ReactNode; as?: "section" | "div"; label?: string }) {
  const Comp = as === "section" ? motion.section : motion.div;
  return (
    <Comp
      aria-label={label}
      className={className}
      initial={{ opacity: 0, y: 26, scale: 0.985 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      transition={{ duration: 0.9, ease: EXPO, delay: 0.05 + i * 0.07 }}
    >
      {children}
    </Comp>
  );
}

function useSize<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [size, setSize] = useState({ w: 0, h: 0 });
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => { if (e) setSize({ w: e.contentRect.width, h: e.contentRect.height }); });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, size] as const;
}

/* =========================================================================
   Dashboard
   ========================================================================= */
function KpiTile({ i, tone, label, tip, value, format, delta, points, more, onMore, children }: {
  i: number; tone: "sky" | "mint" | "lemon" | "coral"; label: string; tip: string; value: number; format: (n: number) => string; delta: number; points?: boolean; more: string; onMore: () => void; children: ReactNode;
}) {
  return (
    <motion.article
      className={`cb-tile cb-${tone} grid min-w-0 gap-3 px-5 pb-4 pt-[18px] max-sm:gap-2 max-sm:p-3.5`}
      initial={{ opacity: 0, y: 14 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.6, ease: [0.22, 1, 0.36, 1], delay: 0.27 + i * 0.08 }}
      whileHover={{ y: -3, transition: { duration: 0.45, ease: [0.22, 1, 0.36, 1] } }}
    >
      <h2 className="cb-muted flex items-center gap-1.5 text-[12.5px] font-semibold">{label} <InfoDot text={tip} /></h2>
      <div className="flex items-end justify-between gap-2.5">
        <div className="grid min-w-0 gap-2">
          <p className="whitespace-nowrap text-[22px] font-semibold leading-[1.1] tracking-[-0.025em] @[1120px]:text-[25px] max-sm:text-[19px]">
            <Count value={value} format={format} duration={1.3} delay={0.45} />
          </p>
          <p className="cb-faint flex flex-wrap items-center gap-1.5 text-[12px]"><Delta v={delta} points={points} /><span className="max-sm:hidden">vs last month</span></p>
        </div>
        <div className="flex h-11 w-[68px] shrink-0 items-end justify-end max-sm:hidden @[1120px]:w-[84px]" aria-hidden="true">{children}</div>
      </div>
      <button type="button" onClick={onMore} className="cb-muted inline-flex w-full items-center gap-1.5 border-t border-dashed border-[var(--cb-line-2)] pt-2.5 text-left text-[12.5px] font-semibold underline decoration-[var(--cb-line-2)] underline-offset-[3px] hover:decoration-current max-sm:text-xs">
        {more}
      </button>
    </motion.article>
  );
}

function MiniBars({ values, delay }: { values: number[]; delay: number }) {
  const max = Math.max(...values);
  return (
    <span className="flex h-[42px] items-stretch gap-[5px]">
      {values.map((v, i) => (
        <span key={i} className="cb-well relative w-[11px] overflow-hidden rounded-[5px] @[1120px]:w-[13px]">
          <motion.span
            className="absolute inset-0 rounded-[5px]"
            style={{ background: i === values.length - 1 ? "var(--cb-primary)" : "var(--cb-c2)" }}
            initial={{ y: "100%" }}
            animate={{ y: `${fillY(v * 0.92, max)}%` }}
            transition={{ duration: 1, ease: EXPO, delay: delay + i * 0.08 }}
          />
        </span>
      ))}
    </span>
  );
}

function Spark({ scope, delay }: { scope: Scope; delay: number }) {
  const id = useId().replace(/:/g, "");
  const r = revenue(scope, "cur");
  const pts = Array.from({ length: 8 }, (_, i) => r[(MONTH - 7 + i + 12) % 12] ?? 0);
  const lo = Math.min(...pts) * 0.9, hi = Math.max(...pts);
  const xy = pts.map((v, i) => [4 + i * (76 / 7), 34 - ((v - lo) / (hi - lo)) * 28] as const);
  const line = xy.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`).join(" ");
  const end = xy[xy.length - 1] ?? [80, 20];
  return (
    <svg viewBox="0 0 84 40" className="h-10 w-full overflow-visible" key={scope}>
      <defs>
        <linearGradient id={`${id}g`} x1="0" x2="0" y1="0" y2="1">
          <stop offset="0" style={{ stopColor: "var(--cb-c1)", stopOpacity: 0.28 }} />
          <stop offset="1" style={{ stopColor: "var(--cb-c1)", stopOpacity: 0 }} />
        </linearGradient>
      </defs>
      <motion.path d={`${line} L80 40 L4 40 Z`} fill={`url(#${id}g)`} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.8, delay: delay + 0.6 }} />
      <motion.path d={line} fill="none" stroke="var(--cb-c1)" strokeWidth={2.2} strokeLinecap="round" strokeLinejoin="round" initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ duration: 1.3, ease: IN_OUT, delay }} />
      <motion.circle cx={end[0]} cy={end[1]} r={3.2} fill="var(--cb-surface)" stroke="var(--cb-c1)" strokeWidth={2.2} initial={{ scale: 0 }} animate={{ scale: 1 }} transition={{ duration: 0.5, ease: BACK, delay: delay + 1.15 }} />
    </svg>
  );
}

function MiniRing({ share, delay }: { share: number; delay: number }) {
  return (
    <span className="relative h-[46px] w-[46px]">
      <svg viewBox="0 0 44 44" className="h-full w-full -rotate-90">
        <circle cx="22" cy="22" r="17" fill="none" strokeWidth={5} stroke="var(--cb-well)" />
        <motion.circle cx="22" cy="22" r="17" fill="none" strokeWidth={5} stroke="var(--cb-c3)" strokeLinecap="round" initial={{ pathLength: 0 }} animate={{ pathLength: share }} transition={{ duration: 1.4, ease: IN_OUT, delay }} />
      </svg>
      <b className="absolute inset-0 grid place-items-center text-[11px] font-semibold"><Count value={share * 100} format={(n) => `${Math.round(n)}%`} duration={1.4} delay={delay} /></b>
    </span>
  );
}

function Equaliser({ values, delay }: { values: number[]; delay: number }) {
  return (
    <span className="flex h-[42px] items-stretch gap-[3px]">
      {values.map((v, i) => (
        <span key={i} className="cb-well relative w-[5px] overflow-hidden rounded-[3px]">
          <motion.span
            className="absolute inset-0 rounded-[3px]"
            style={{ background: i === values.length - 1 ? "var(--cb-primary)" : "var(--cb-c2)" }}
            initial={{ y: "100%" }}
            animate={{ y: `${fillY(v, 1)}%` }}
            transition={{ duration: 0.9, ease: EXPO, delay: delay + i * 0.04 }}
          />
        </span>
      ))}
    </span>
  );
}

const TICKS = 31;
const GAUGE_ARC = "M30 125 A90 90 0 0 1 210 125";
const TICK_LINES = Array.from({ length: TICKS }, (_, i) => {
  const a = Math.PI - (i / (TICKS - 1)) * Math.PI;
  const r1 = 104, r2 = i % 5 === 0 ? 113 : 109;
  return { x1: 120 + r1 * Math.cos(a), y1: 125 - r1 * Math.sin(a), x2: 120 + r2 * Math.cos(a), y2: 125 - r2 * Math.sin(a) };
});

/** One tweened value drives the arc, the knob, the ticks and the figure. */
function Gauge({ score, scoreD }: { score: number; scoreD: number }) {
  const id = useId().replace(/:/g, "");
  const reduce = useReducedMotion();
  const v = useMotionValue(0);
  const first = useRef(true);
  useEffect(() => {
    if (reduce) { v.set(score); return; }
    const c = animate(v, score, { duration: 1.7, delay: first.current ? 0.45 : 0, ease: IN_OUT });
    first.current = false;
    return () => c.stop();
  }, [score, reduce, v]);
  const len = useTransform(v, (x) => x / 100);
  const kx = useTransform(v, (x) => 120 + 90 * Math.cos(Math.PI - (x / 100) * Math.PI));
  const ky = useTransform(v, (x) => 125 - 90 * Math.sin(Math.PI - (x / 100) * Math.PI));
  const txt = useTransform(v, (x) => String(Math.round(x)));
  const [lit, setLit] = useState(-1);
  useMotionValueEvent(v, "change", (x) => {
    const n = x > 0.5 ? Math.round((x / 100) * (TICKS - 1)) : -1;
    setLit((p) => (p === n ? p : n));
  });
  return (
    <div className="relative mx-auto mt-0.5 w-full max-w-[290px]">
      <svg viewBox="0 0 240 136" className="block h-auto w-full overflow-visible" role="img" aria-label={`Sales score ${score} of 100`}>
        <defs>
          <linearGradient id={`${id}g`} x1="0" x2="1" y1="0" y2="0">
            <stop offset="0" style={{ stopColor: "var(--cb-c2)" }} />
            <stop offset=".55" style={{ stopColor: "var(--cb-c1)" }} />
            <stop offset="1" style={{ stopColor: "var(--cb-c4)" }} />
          </linearGradient>
        </defs>
        <g>
          {TICK_LINES.map((t, i) => (
            <line key={i} x1={t.x1} y1={t.y1} x2={t.x2} y2={t.y2} stroke="var(--cb-primary)" strokeWidth={2} strokeLinecap="round" style={{ opacity: i <= lit ? 0.85 : 0.14, transition: "opacity .25s" }} />
          ))}
        </g>
        <path d={GAUGE_ARC} fill="none" stroke="var(--cb-well)" strokeWidth={16} strokeLinecap="round" />
        <motion.path d={GAUGE_ARC} fill="none" stroke={`url(#${id}g)`} strokeWidth={16} strokeLinecap="round" style={{ pathLength: len }} />
        <motion.circle r={10} cx={kx} cy={ky} fill="var(--cb-surface)" stroke="var(--cb-primary)" strokeWidth={3} />
        <motion.circle r={4} cx={kx} cy={ky} fill="var(--cb-primary)" />
      </svg>
      <div className="absolute inset-x-0 bottom-0 grid justify-items-center gap-0.5">
        <p className="flex items-center gap-1.5">
          <motion.b className="text-[34px] font-semibold leading-none tracking-[-0.035em]">{txt}</motion.b>
          <span className={`cb-delta ${scoreD < 0 ? "is-down" : ""}`}><ArrowUp size={12} strokeWidth={2.4} aria-hidden="true" />{scoreD >= 0 ? "+" : "−"}{Math.abs(scoreD)}</span>
        </p>
        <small className="cb-faint text-xs">of 100 points</small>
      </div>
    </div>
  );
}

function RevenueChart({
  scope,
  currency,
  billingMonths = [],
  billingLoading = false,
  billingError = null,
}: {
  scope: Scope;
  currency: BillingCurrency;
  billingMonths?: BillingSummaryMonth[];
  billingLoading?: boolean;
  billingError?: string | null;
}) {
  const [year, setYear] = useState<"cur" | "prev">("cur");
  const useLiveBilling = IS_API_MODE && billingMonths.length > 0;
  const liveSlice = useLiveBilling ? billingMonths.slice(-12) : [];
  const defaultIdx = useLiveBilling ? Math.max(0, liveSlice.length - 1) : MONTH;
  const [pinned, setPinned] = useState(defaultIdx);
  const [shown, setShown] = useState(defaultIdx);
  useEffect(() => {
    if (useLiveBilling) {
      const idx = Math.max(0, liveSlice.length - 1);
      setPinned(idx);
      setShown(idx);
    }
  }, [useLiveBilling, liveSlice.length]);
  const [capKey, setCapKey] = useState(0);
  const [entered, setEntered] = useState(false);
  const [plotRef, plot] = useSize<HTMLDivElement>();
  const colsRef = useRef<HTMLDivElement>(null);
  const btns = useRef<(HTMLButtonElement | null)[]>([]);
  const reduce = useReducedMotion();
  useEffect(() => { const t = window.setTimeout(() => setEntered(true), reduce ? 0 : 1500); return () => window.clearTimeout(t); }, [reduce]);

  if (IS_API_MODE && billingLoading && billingMonths.length === 0) {
    return (
      <div className="grid h-[290px] place-items-center text-[13px] cb-muted">
        Loading monthly billing summary...
      </div>
    );
  }
  if (IS_API_MODE && billingError && billingMonths.length === 0) {
    return (
      <div role="alert" className="grid h-[290px] place-items-center text-[13px] text-[var(--cb-down)]">
        {billingError}
      </div>
    );
  }

  const labels = useLiveBilling
    ? liveSlice.map((m) => {
        const [y, mo] = m.month.split("-");
        const mi = Number(mo) - 1;
        return MONTHS[mi] ? `${MONTHS[mi]} '${y.slice(2)}` : m.month;
      })
    : MONTHS;
  const data = useLiveBilling
    ? liveSlice.map((m) => m.billed_usd / 1000)
    : revenue(scope, year);
  const prev = revenue(scope, "prev");
  const cur = revenue(scope, "cur");
  const max = useLiveBilling
    ? Math.max(10, Math.ceil(Math.max(...data, 1) * 1.15 / 10) * 10)
    : axisMax(scope);
  const isFc = (i: number) => !useLiveBilling && year === "cur" && i > MONTH;
  const done = data.filter((_, i) => !isFc(i));
  const avg = done.reduce((a, b) => a + b, 0) / Math.max(1, done.length);
  const total = done.reduce((a, b) => a + b, 0) * 1000;
  const yr = year === "cur" ? YEAR : YEAR - 1;
  const safeShown = Math.min(shown, Math.max(0, data.length - 1));
  const v = data[safeShown] ?? 0;
  const liveItem = useLiveBilling ? liveSlice[safeShown] : undefined;
  const yoy = !useLiveBilling && year === "cur" ? ((cur[safeShown] ?? 0) - (prev[safeShown] ?? 1)) / (prev[safeShown] ?? 1) : null;
  const H = plot.h || 238;
  const barTop = (H * fillY(v, max)) / 100;
  const tipY = Math.max(-10, barTop - 96 - 14);
  const colCount = Math.max(1, data.length);
  const nearest = (x: number) => {
    const box = colsRef.current?.getBoundingClientRect();
    if (!box || !box.width) return safeShown;
    return Math.max(0, Math.min(colCount - 1, Math.floor(((x - box.left) / box.width) * colCount)));
  };
  const onKey = (i: number) => (e: ReactKeyboardEvent<HTMLButtonElement>) => {
    const n = e.key === "ArrowRight" ? i + 1 : e.key === "ArrowLeft" ? i - 1 : e.key === "Home" ? 0 : e.key === "End" ? colCount - 1 : -1;
    if (n < 0 || n >= colCount) return;
    e.preventDefault();
    setPinned(n); setShown(n);
    btns.current[n]?.focus();
  };
  const glide = entered ? { duration: 0.55, ease: EXPO } : { duration: 0.7, ease: EXPO, delay: 1.5 };
  const yPad = currency === "INR" ? "pl-[76px] max-sm:pl-[64px]" : "pl-12 max-sm:pl-[42px]";
  const yLeft = currency === "INR" ? "left-[76px] max-sm:left-[64px]" : "left-12 max-sm:left-[42px]";
  const yLabelW = currency === "INR" ? "w-[68px] max-sm:w-[56px]" : "w-11 max-sm:w-9";
  return (
    <>
      <header className="mb-3.5 flex min-h-8 flex-wrap items-center gap-x-2.5 gap-y-1">
        <h2 className="flex items-center gap-1.5 text-[15px] font-semibold">
          {useLiveBilling ? "Monthly billed & collected" : "Realized fees"}
          <InfoDot
            text={
              useLiveBilling
                ? "Monthly billed, paid, and outstanding invoice totals from GET /billing/summary."
                : `Monthly realized legal fees. November and December ${YEAR} are the forecast.`
            }
          />
        </h2>
        <span className="cb-faint text-[12.5px] max-sm:order-3 max-sm:w-full">
          {fmtMoney(total, currency)} {useLiveBilling ? `across ${colCount} months` : year === "cur" ? "so far this year" : `in ${YEAR - 1}`}
        </span>
        {!useLiveBilling && (
          <div className="ml-auto">
            <Segmented small label="Year" items={[{ id: "prev", label: String(YEAR - 1) }, { id: "cur", label: String(YEAR) }]} value={year} onChange={(y) => setYear(y as "cur" | "prev")} />
          </div>
        )}
      </header>
      <div className="relative pb-7">
        <div ref={plotRef} className="relative h-[238px] max-sm:h-[210px]">
          <div className="absolute inset-0 flex flex-col justify-between" aria-hidden="true">
            {Array.from({ length: 5 }, (_, i) => (
              <div key={i} className={`relative h-0 ${yPad}`}>
                <motion.i className="block origin-left border-t border-dashed border-[var(--cb-line-2)]" initial={{ scaleX: 0 }} animate={{ scaleX: 1 }} transition={{ duration: 1.1, ease: EXPO, delay: 0.55 + i * 0.06 }} />
                <span className={`cb-faint absolute left-0 -top-2 whitespace-nowrap text-right text-[11px] ${yLabelW}`}>
                  <Count value={max * (1 - i / 4)} format={(n) => (n < 0.5 ? (currency === "INR" ? "₹0" : "$0") : fmtMoneyK(n * 1000, currency))} duration={0.9} />
                </span>
              </div>
            ))}
          </div>
          <motion.div
            className={`pointer-events-none absolute right-0 top-0 z-[2] h-0 border-t-[1.5px] border-dashed border-[var(--cb-c4)] ${yLeft}`}
            initial={{ opacity: 0, y: H }}
            animate={{ opacity: 1, y: H * (1 - avg / max) }}
            transition={{ duration: 1, ease: EXPO, delay: entered ? 0.15 : 1.3 }}
            aria-hidden="true"
          >
            <span className="absolute -top-[21px] right-0 whitespace-nowrap rounded-md bg-[var(--cb-sea-soft)] px-[7px] py-px text-[11px] font-semibold text-[var(--cb-sea)]">avg {fmtMoneyK(avg * 1000, currency)}</span>
          </motion.div>
          <div
            ref={colsRef}
            role="group"
            aria-label={`Monthly revenue, ${yr}. Use the arrow keys to read each month.`}
            className={`absolute inset-y-0 right-0 grid ${yLeft}`}
            style={{ gridTemplateColumns: `repeat(${colCount}, minmax(0, 1fr))` }}
            onPointerMove={(e) => { if (e.pointerType === "mouse") { const i = nearest(e.clientX); if (i !== safeShown) setShown(i); } }}
            onPointerLeave={(e) => { if (e.pointerType === "mouse") setShown(pinned); }}
            onClick={(e) => { const i = nearest(e.clientX); setPinned(i); setShown(i); setCapKey((k) => k + 1); }}
          >
            <motion.div
              className="pointer-events-none absolute inset-y-0 left-0 z-[1] flex justify-center"
              style={{ width: `calc(100% / ${colCount})` }}
              initial={{ x: "0%", opacity: 0 }}
              animate={{ x: `${safeShown * 100}%`, opacity: 1 }}
              transition={{ x: glide, opacity: { duration: 0.3, delay: entered ? 0 : 1.4 } }}
              aria-hidden="true"
            >
              <span className="relative h-full w-[min(30px,66%)] overflow-hidden rounded-full">
                <motion.span
                  className={`cb-lens absolute inset-0 rounded-full ${isFc(safeShown) ? "is-fc" : ""}`}
                  initial={{ y: "100%" }}
                  animate={{ y: `${fillY(v, max)}%` }}
                  transition={entered ? { duration: 0.6, ease: EXPO } : { duration: 0.8, ease: EXPO, delay: 1.5 }}
                >
                  <motion.span key={capKey} className="absolute left-1/2 top-[7px] -ml-[5px] h-2.5 w-2.5 rounded-full bg-white shadow-[0_0_0_4px_rgba(255,255,255,.3)]" initial={{ scale: capKey ? 1.8 : 1 }} animate={{ scale: 1 }} transition={{ duration: 0.6, ease: BACK }} />
                </motion.span>
              </span>
            </motion.div>
            {labels.map((m, i) => (
              <button
                key={m}
                ref={(el) => { btns.current[i] = el; }}
                type="button"
                tabIndex={i === pinned ? 0 : -1}
                aria-label={`${m}: ${fmtMoneyK((data[i] ?? 0) * 1000, currency)}${isFc(i) ? " forecast" : ""}`}
                onFocus={() => setShown(i)}
                onBlur={() => setShown(pinned)}
                onKeyDown={onKey(i)}
                className="group relative flex h-full justify-center rounded-[10px] focus-visible:outline-offset-[-2px]"
              >
                <span className="relative h-full w-[min(30px,66%)] overflow-hidden rounded-full">
                  <motion.span
                    className={`absolute inset-0 rounded-full ${isFc(i) ? "cb-hatch-fc" : "cb-hatch"}`}
                    initial={{ y: "100%" }}
                    animate={{ y: `${fillY(data[i] ?? 0, max)}%` }}
                    transition={{ duration: entered ? 0.77 : 1.1, ease: EXPO, delay: (entered ? 0.05 : 0.55) + i * (entered ? 0.03 : 0.045) }}
                  />
                </span>
                <motion.span
                  className={`absolute -bottom-[25px] whitespace-nowrap text-[11px] transition-colors ${i === safeShown ? "font-semibold" : "cb-faint"}`}
                  initial={{ opacity: 0, y: 6 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ duration: 0.5, delay: 0.5 + i * 0.03 }}
                >
                  {m}
                </motion.span>
              </button>
            ))}
            <motion.div
              className="pointer-events-none absolute left-0 top-0 z-[3]"
              style={{ width: `calc(100% / ${colCount})` }}
              initial={{ x: "0%", y: tipY, opacity: 0, scale: 0.9 }}
              animate={{ x: `${safeShown * 100}%`, y: tipY, opacity: 1, scale: 1 }}
              transition={{ x: glide, y: glide, opacity: { duration: 0.4, delay: entered ? 0 : 1.95 }, scale: { duration: 0.5, ease: BACK, delay: entered ? 0 : 1.95 } }}
              aria-hidden="true"
            >
              <motion.div
                className="cb-tip absolute left-1/2 top-0 min-w-[176px] rounded-xl px-3 py-2.5 text-xs"
                initial={false}
                animate={{ x: `-${10 + (safeShown / Math.max(1, colCount - 1)) * 80}%` }}
                transition={glide}
              >
                <p className="mb-[7px] flex items-center justify-between gap-2 font-semibold">
                  <span>{liveItem ? liveItem.month : `${labels[safeShown]} ${yr}`}</span>
                  {isFc(safeShown) && <em className="rounded-[5px] bg-[rgba(142,195,234,.25)] px-1.5 py-px text-[11px] not-italic">Forecast</em>}
                </p>
                {liveItem ? (
                  <dl className="m-0 grid gap-1">
                    <div className="flex justify-between gap-[18px]"><dt className="opacity-70">Billed</dt><dd className="m-0 font-semibold">{fmtMoney(liveItem.billed_usd, currency)}</dd></div>
                    <div className="flex justify-between gap-[18px]"><dt className="opacity-70">Paid</dt><dd className="m-0 font-semibold is-up">{fmtMoney(liveItem.paid_usd, currency)}</dd></div>
                    <div className="flex justify-between gap-[18px]"><dt className="opacity-70">Outstanding</dt><dd className="m-0 font-semibold is-down">{fmtMoney(liveItem.outstanding_usd, currency)}</dd></div>
                  </dl>
                ) : (
                  <dl className="m-0 grid gap-1">
                    <div className="flex justify-between gap-[18px]"><dt className="opacity-70">Fees</dt><dd className="m-0 font-semibold"><Count value={v * 1000} format={(n) => fmtMoney(n, currency)} duration={0.6} /></dd></div>
                    <div className="flex justify-between gap-[18px]"><dt className="opacity-70">Matters</dt><dd className="m-0 font-semibold"><Count value={(v * 1000) / MATTER_AVG[scope]} format={num} duration={0.6} /></dd></div>
                    <div className="flex justify-between gap-[18px]">
                      <dt className="opacity-70">vs last year</dt>
                      <dd className={`m-0 font-semibold ${yoy === null ? "" : yoy >= 0 ? "is-up" : "is-down"}`}>{yoy === null ? "—" : `${yoy >= 0 ? "+" : "−"}${Math.abs(yoy * 100).toFixed(1)}%`}</dd>
                    </div>
                  </dl>
                )}
              </motion.div>
            </motion.div>
          </div>
        </div>
        <p className="sr-only" aria-live="polite">{labels[safeShown]}: {fmtMoney(v * 1000, currency)} revenue{isFc(safeShown) ? " (forecast)" : ""}.</p>
      </div>
    </>
  );
}

function Heatmap({ scope }: { scope: Scope }) {
  const h = heat(scope);
  const max = Math.max(...h.flat());
  const level = (v: number) => (v <= 0 ? 0 : Math.max(1, Math.ceil((v / max) * 4)));
  const [hot, setHot] = useState<{ r: number; c: number; x: number; y: number } | null>(null);
  const cardRef = useRef<HTMLDivElement>(null);
  const first = useRef(true);
  useEffect(() => { first.current = false; }, []);
  const busiest = h.flatMap((row, r) => row.map((v, c) => ({ v, r, c }))).sort((a, b) => b.v - a.v)[0];
  const show = (r: number, c: number, el: HTMLElement) => {
    const card = cardRef.current?.getBoundingClientRect();
    const rc = el.getBoundingClientRect();
    if (!card) return;
    setHot({ r, c, x: rc.left - card.left + rc.width / 2, y: rc.top - card.top });
  };
  return (
    <div ref={cardRef} className="relative">
      <header className="mb-3.5 flex min-h-8 items-center gap-2.5">
        <h2 className="flex items-center gap-1.5 text-[15px] font-semibold">Research &amp; review hours <InfoDot text="Attorney, paralegal, and intern hours logged across time bands, last 4 weeks." /></h2>
        <div className="cb-faint ml-auto flex items-center gap-1 text-[11px]" aria-hidden="true">
          <span className="mx-[3px]">0</span>
          {[0, 1, 2, 3, 4].map((l) => <i key={l} className={`h-3.5 w-3.5 rounded ${l >= 3 ? "max-sm:hidden" : ""}`} style={{ background: `var(--cb-heat-${l})` }} />)}
          <span className="mx-[3px]">{max}h</span>
        </div>
      </header>
      <div className="grid grid-cols-[98px_repeat(7,minmax(0,1fr))] items-center gap-[7px] max-md:grid-cols-[50px_repeat(7,minmax(0,1fr))] max-md:gap-[5px]" role="img" aria-label={busiest ? `Busiest: ${DAYS[busiest.c]} ${DAYPARTS[busiest.r]} with ${num(busiest.v)} hours.` : "Research & review hours"} onPointerLeave={() => setHot(null)}>
        <span />
        {DAYS.map((d) => <span key={d} className="cb-faint text-center text-[11px]">{d}</span>)}
        {h.map((row, r) => (
          <div key={r} className="contents">
            <span className="cb-faint whitespace-nowrap text-[11px]"><span className="max-md:hidden">{DAYPARTS[r]}</span><span className="md:hidden">{DAYPART_SHORT[r]}</span></span>
            {row.map((v, c) => {
              const dist = Math.hypot(r - 1.5, c - 3);
              return (
                <span key={c} className="h-8 max-md:h-[26px]" onPointerEnter={(e) => show(r, c, e.currentTarget)}>
                  <motion.i
                    key={`${scope}`}
                    className="block h-full rounded-[10px] max-md:rounded-[7px]"
                    style={{ background: `var(--cb-heat-${level(v)})`, boxShadow: hot && hot.r === r && hot.c === c ? "0 0 0 2px var(--cb-surface), 0 0 0 3.5px var(--cb-primary)" : undefined, transition: "background-color .35s, box-shadow .2s" }}
                    initial={first.current ? { scale: 0.3, opacity: 0 } : { scale: 0.55, opacity: 0.4 }}
                    animate={{ scale: 1, opacity: 1 }}
                    transition={first.current ? { duration: 0.7, ease: BACK, delay: 0.6 + (r * 7 + c) * 0.027 } : { duration: 0.6, ease: BACK, delay: 0.1 + dist * 0.06 }}
                  />
                </span>
              );
            })}
          </div>
        ))}
      </div>
      <AnimatePresence>
        {hot && (
          <motion.div
            className="cb-tip pointer-events-none absolute left-0 top-0 z-[3] grid gap-px whitespace-nowrap rounded-[10px] px-[11px] py-[7px] text-xs"
            initial={{ opacity: 0, scale: 0.94, x: hot.x, y: hot.y - 52 }}
            animate={{ opacity: 1, scale: 1, x: hot.x, y: hot.y - 52 }}
            exit={{ opacity: 0, scale: 0.94 }}
            transition={{ x: { duration: 0.35, ease: [0.22, 1, 0.36, 1] }, y: { duration: 0.35, ease: [0.22, 1, 0.36, 1] }, default: { duration: 0.25, ease: BACK } }}
            style={{ translateX: "-50%" }}
            aria-hidden="true"
          >
            <b className="font-semibold">{num(h[hot.r]?.[hot.c] ?? 0)} hrs</b>
            <span className="opacity-70">{DAYS[hot.c]}, {DAYPARTS[hot.r]}</span>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

const GAP = 1.4;
function Donut({ scope }: { scope: Scope }) {
  const v = visitSplit(scope);
  const [focus, setFocus] = useState(-1);
  const first = useRef(true);
  useEffect(() => { first.current = false; }, []);
  let acc = 0;
  const segs = v.parts.map((p) => { const s = { start: acc, len: (p.value / v.total) * 100 }; acc += s.len; return s; });
  const big = v.parts.reduce((b, p, j) => (p.value > (v.parts[b]?.value ?? 0) ? j : b), 0);
  const k = focus < 0 ? big : focus;
  const p = v.parts[k];
  return (
    <>
      <header className="mb-3.5 flex min-h-8 items-center"><h2 className="flex items-center gap-1.5 text-[15px] font-semibold">{v.label} <InfoDot text="Billable and review hours logged this month by practice area." /></h2></header>
      <div className="grid grid-cols-[minmax(0,1fr)_168px] items-center gap-[18px] max-sm:grid-cols-1">
        <div className="min-w-0">
          <p className="text-[26px] font-semibold leading-[1.1] tracking-[-0.025em]"><Count value={v.total} format={num} duration={1.3} delay={first.current ? 0.8 : 0.1} /></p>
          <p className="cb-faint mt-1.5 flex items-center gap-1.5 text-[12.5px]">vs last month <Delta v={v.delta} /></p>
          <ul className="m-0 mt-3.5 grid list-none gap-0.5 p-0">
            {v.parts.map((part, i) => (
              <li key={i}>
                <button
                  type="button"
                  aria-pressed={focus === i}
                  aria-label={`${part.label}: ${num(part.value)} (${Math.round((part.value / v.total) * 100)}%)`}
                  onPointerEnter={() => setFocus(i)}
                  onPointerLeave={() => setFocus(-1)}
                  onFocus={() => setFocus(i)}
                  onBlur={() => setFocus(-1)}
                  onClick={() => setFocus((f) => (f === i ? -1 : i))}
                  className={`-ml-2 flex w-full items-center gap-[9px] rounded-[9px] px-2 py-1.5 transition-[background-color,opacity] duration-200 hover:bg-[var(--cb-well)] ${focus >= 0 && focus !== i ? "opacity-40" : ""}`}
                >
                  <i className="h-2.5 w-2.5 flex-none rounded-[3px]" style={{ background: `var(--cb-c${i + 1})` }} />
                  <motion.span key={`${scope}-${part.label}`} className="cb-muted flex-1 text-left text-[12.5px]" initial={first.current ? false : { opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.45, delay: 0.1 + i * 0.05 }}>{part.label}</motion.span>
                  <b className="text-[12.5px] font-semibold"><Count value={part.value} format={num} duration={1.1} delay={first.current ? 0.8 : 0.1} /></b>
                </button>
              </li>
            ))}
          </ul>
        </div>
        <div className="relative aspect-square w-[168px] max-sm:row-start-1 max-sm:w-40 max-sm:justify-self-center">
          <svg viewBox="0 0 160 160" className="block h-full w-full overflow-visible" role="img" aria-label={`${v.label} by source`}>
            <circle cx="80" cy="80" r="62" fill="none" stroke="var(--cb-well)" strokeWidth={20} />
            {segs.map((s, i) => (
              <motion.circle
                key={i}
                cx="80" cy="80" r="62" fill="none" strokeWidth={20}
                stroke={`var(--cb-c${i + 1})`}
                className="cursor-pointer"
                onPointerEnter={() => setFocus(i)}
                onPointerLeave={() => setFocus(-1)}
                initial={{ pathLength: 0, rotate: -90 }}
                animate={{ pathLength: Math.max(0, s.len - GAP) / 100, rotate: -90 + (s.start + GAP / 2) * 3.6, opacity: focus < 0 || focus === i ? 1 : 0.32, scale: focus === i ? 1.06 : 1 }}
                transition={{ pathLength: { duration: first.current ? 1.1 : 0.9, ease: IN_OUT, delay: first.current ? 0.7 + i * 0.18 : 0.1 }, rotate: { duration: first.current ? 1.1 : 0.9, ease: IN_OUT, delay: first.current ? 0.7 + i * 0.18 : 0.1 }, default: { duration: 0.45, ease: [0.22, 1, 0.36, 1] } }}
                style={{ originX: "50%", originY: "50%" }}
              />
            ))}
          </svg>
          <div className="pointer-events-none absolute inset-0 grid place-content-center text-center">
            <b className="text-[26px] font-semibold leading-[1.1] tracking-[-0.03em]"><Count value={p ? (p.value / v.total) * 100 : 0} format={(n) => `${Math.round(n)}%`} duration={0.6} /></b>
            <small className="cb-faint text-xs">{p?.label}</small>
          </div>
        </div>
      </div>
    </>
  );
}

function DashboardView({
  storeName,
  role,
  currency,
  onGo,
  onAskPhilco,
  toast,
  tasksCount,
  workspace,
  billingMonths = [],
  billingLoading = false,
  billingError = null,
}: {
  storeName: string;
  role: UserRole;
  currency: BillingCurrency;
  onGo: (v: View) => void;
  onAskPhilco?: (prompt: string) => void;
  toast: (t: string) => void;
  tasksCount: number;
  workspace?: PhilcoWorkspaceData | null;
  billingMonths?: BillingSummaryMonth[];
  billingLoading?: boolean;
  billingError?: string | null;
}) {
  const [scope, setScope] = useState<Scope>("all");
  const [exported, setExported] = useState(false);
  const k = KPI[scope];
  const r = revenue(scope, "cur");
  const rev = (r[MONTH] ?? 0) * 1000, prevRev = (r[MONTH - 1] ?? 1) * 1000;
  const last3 = [r[MONTH - 2] ?? 0, r[MONTH - 1] ?? 0, r[MONTH] ?? 0];
  const asOf = workspace?.metadata?.asOf ?? "2025-12-31";
  const useLiveBilling = IS_API_MODE && billingMonths.length > 0;
  const totalBilled = billingMonths.reduce((s, m) => s + m.billed_usd, 0);
  const totalPaid = billingMonths.reduce((s, m) => s + m.paid_usd, 0);
  const totalOutstanding = billingMonths.reduce((s, m) => s + m.outstanding_usd, 0);
  const totalBilledHours = billingMonths.reduce((s, m) => s + m.billed_hours, 0);
  const paidRate = totalBilled > 0 ? totalPaid / totalBilled : 0;
  const doExport = () => {
    const label = { all: "all-practice", online: "litigation", store: "corporate" }[scope];
    const rows: (string | number)[][] = useLiveBilling
      ? [
          [storeName, `Billing summary (Data as of ${asOf})`], [],
          ["Key figure", "Value"],
          ["Total Billed", fmtMoney(totalBilled, currency)],
          ["Collected (Paid)", fmtMoney(totalPaid, currency)],
          ["Outstanding", fmtMoney(totalOutstanding, currency)],
          ["Billed Hours", Math.round(totalBilledHours)], [],
          ["Month", `Billed (${currency})`, `Paid (${currency})`, `Outstanding (${currency})`],
          ...billingMonths.map((m) => [
            m.month,
            fmtMoney(m.billed_usd, currency),
            fmtMoney(m.paid_usd, currency),
            fmtMoney(m.outstanding_usd, currency),
          ]),
        ]
      : [
          [storeName, `Practice export (${label})`], [],
          ["Key figure", "Value"], ["Billable WIP", fmtMoney(k.active, currency)], ["Realized fees", fmtMoney(rev, currency)], ["Billable hours", k.units], ["Filing SLA rate", pct(k.conv, 1)], ["Practice score", k.score], [],
          ["Month", `Fees ${YEAR} (${currency})`], ...MONTHS.map((m, i) => [m + (i > MONTH ? " (forecast)" : ""), fmtMoney((r[i] ?? 0) * 1000, currency)]),
        ];
    const csv = rows.map((row) => row.map((c) => (/[",\n]/.test(String(c)) ? `"${String(c).replace(/"/g, '""')}"` : String(c))).join(",")).join("\n");
    try {
      const url = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
      const a = document.createElement("a");
      a.href = url; a.download = `philco-${label}-${asOf}.csv`; a.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch { /* a sandboxed preview may block downloads: the toast still confirms */ }
    setExported(true);
    window.setTimeout(() => setExported(false), 1600);
    toast(`Exported philco-${label}-${asOf}.csv`);
  };
  return (
    <div className="flex flex-col gap-4">
      <motion.div className="flex flex-wrap items-center justify-between gap-2.5" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.6, delay: 0.15 }}>
        <div className="max-sm:flex-1 max-sm:[&>div]:w-full">
          <Segmented tabs label="Practice group" items={SCOPES} value={scope} onChange={setScope} />
        </div>
        <p className="cb-faint flex items-center gap-1.5 text-[12.5px] max-md:hidden"><Clock size={15} aria-hidden="true" />Data as of {asOf}</p>
        <div className="flex gap-2 max-sm:w-full">
          <button type="button" className="cb-btn max-sm:flex-1" onClick={() => onGo("orders")}><Kanban size={16} aria-hidden="true" />Task table ({tasksCount})</button>
          <button type="button" className="cb-btn cb-btn-ink max-sm:flex-1" onClick={doExport}>
            <motion.span key={String(exported)} initial={{ scale: 0.72 }} animate={{ scale: 1 }} transition={{ duration: 0.55, ease: BACK }} className="inline-flex">
              {exported ? <Check size={16} aria-hidden="true" /> : <Download size={16} aria-hidden="true" />}
            </motion.span>
            Export
          </button>
        </div>
      </motion.div>

      {role === "intern" && (
        <div className="cb-pane flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-[13px]">
          <div>
            <b className="font-semibold">Task Team 1 Clearance</b>
            <span className="cb-muted ml-2">Your task queue is scoped to Task Team 1. Open any task or ask Philco for full instructions.</span>
          </div>
          {onAskPhilco && (
            <button type="button" className="cb-btn cb-btn-ink cb-btn-sm" onClick={() => onAskPhilco("Show my Task Team 1 tasks and next steps")}>
              Ask Philco
            </button>
          )}
        </div>
      )}

      <div className="@container" role="tabpanel" aria-label={SCOPES.find((s) => s.id === scope)?.label}>
        <div className="grid grid-cols-12 gap-4 max-sm:gap-3">
          <section aria-label="Key figures" className="col-span-12 grid grid-cols-2 gap-4 max-sm:gap-2.5 @[1060px]:grid-cols-4">
            <KpiTile
              i={0}
              tone="sky"
              label={useLiveBilling ? "Total billed" : "Billable WIP"}
              tip={useLiveBilling ? "Total invoiced fees across all billing months." : "Work in progress logged across active matters pending billing."}
              value={useLiveBilling ? totalBilled : k.active}
              format={(n) => fmtMoneyK(n, currency)}
              delta={useLiveBilling ? 0 : k.activeD}
              more="See task table"
              onMore={() => onGo("orders")}
            >
              <MiniBars values={useLiveBilling ? billingMonths.slice(-3).map((m) => m.billed_usd / 1000) : last3} delay={0.45} />
            </KpiTile>
            <KpiTile
              i={1}
              tone="mint"
              label={useLiveBilling ? "Collected (paid)" : "Realized fees"}
              tip={useLiveBilling ? "Total paid invoice amounts across all billing months." : "Collected legal fees this month across selected practice groups."}
              value={useLiveBilling ? totalPaid : rev}
              format={(n) => fmtMoneyK(n, currency)}
              delta={useLiveBilling ? paidRate - 1 : (rev - prevRev) / prevRev}
              more="See task table"
              onMore={() => onGo("orders")}
            >
              <Spark scope={scope} delay={0.45} />
            </KpiTile>
            <KpiTile
              i={2}
              tone="lemon"
              label={useLiveBilling ? "Billed hours" : "Billable hours"}
              tip="Logged billable hours across invoiced matters."
              value={useLiveBilling ? totalBilledHours : k.units}
              format={num}
              delta={useLiveBilling ? 0 : k.unitsD}
              more="See dockets"
              onMore={() => onGo("workspace")}
            >
              <MiniRing share={useLiveBilling ? Math.min(1, paidRate) : Math.min(1, k.units / UNIT_TARGET[scope])} delay={0.45} />
            </KpiTile>
            <KpiTile
              i={3}
              tone="coral"
              label={useLiveBilling ? "Outstanding" : "Filing SLA rate"}
              tip={useLiveBilling ? "Pending and overdue invoice balance." : "Share of court and regulatory deadlines met ahead of cutoff."}
              value={useLiveBilling ? totalOutstanding : k.conv}
              format={(n) => (useLiveBilling ? fmtMoneyK(n, currency) : pct(n, 1))}
              delta={useLiveBilling ? 0 : k.convD}
              points={!useLiveBilling}
              more="See task table"
              onMore={() => onGo("orders")}
            >
              <Equaliser values={EQ[scope]} delay={0.45} />
            </KpiTile>
          </section>

          <Land i={1} className="cb-ocean col-span-12 flex flex-col p-5 max-sm:p-4 @[700px]:grid @[700px]:grid-cols-2 @[700px]:items-center @[700px]:gap-x-6 @[1100px]:col-span-4 @[1100px]:flex" label="Practice performance">
            <header className="mb-3.5 flex min-h-8 items-center @[700px]:col-span-2"><h2 className="flex items-center gap-1.5 text-[15px] font-semibold">Practice performance <InfoDot text="Composite index of realization, billable utilization, and filing SLA." /></h2></header>
            <Gauge score={k.score} scoreD={k.scoreD} />
            <div className="flex flex-col @[1100px]:contents">
              <AnimatePresence mode="wait" initial={false}>
                <motion.div key={k.note[0]} className="mt-4 grid gap-1" aria-live="polite" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -6, transition: { duration: 0.2 } }} transition={{ duration: 0.5, ease: [0.22, 1, 0.36, 1] }}>
                  <h3 className="text-sm font-semibold">{k.note[0]}</h3>
                  <p className="cb-muted text-[12.5px]">{k.note[1]}</p>
                </motion.div>
              </AnimatePresence>
              <button type="button" onClick={() => onGo("workspace")} className="mt-auto inline-flex items-center gap-1.5 self-start pt-3.5 text-[12.5px] font-semibold underline decoration-[var(--cb-line-2)] underline-offset-[3px] hover:decoration-current">
                Review open dockets <ArrowRight size={14} aria-hidden="true" />
              </button>
            </div>
          </Land>

          <Land i={2} className="cb-pane col-span-12 p-5 max-sm:p-4 @[1100px]:col-span-8" label="Realized fees">
            <RevenueChart
              scope={scope}
              currency={currency}
              billingMonths={billingMonths}
              billingLoading={billingLoading}
              billingError={billingError}
            />
          </Land>

          <Land i={3} className="cb-pane col-span-12 p-5 max-sm:p-4 @[1100px]:col-span-7" label="Research & review hours">
            <Heatmap scope={scope} />
          </Land>

          <Land i={4} className="cb-pane col-span-12 p-5 max-sm:p-4 @[1100px]:col-span-5" label="Hours by practice">
            <Donut scope={scope} />
          </Land>

          {role === "manager" && (
            <PhilcoActivityPreview onOpenFull={() => onGo("philco-log")} />
          )}
        </div>
      </div>
    </div>
  );
}

/* =========================================================================
   Task Table
   ========================================================================= */
type TaskTab = "all" | TaskStatus;
const TASK_TABS: { id: TaskTab; label: string }[] = [
  { id: "all", label: "All" }, { id: "assigned", label: "Assigned" }, { id: "in_progress", label: "In Progress" },
  { id: "in_review", label: "In Review" }, { id: "approved", label: "Approved" }, { id: "filed", label: "Filed" },
];

function StatusDot({ s }: { s: TaskStatus }) {
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap text-[12.5px] font-medium">
      <span className="h-2 w-2 rounded-full" style={{ background: STATUS_DOT[s] }} aria-hidden="true" />
      {STATUS_LABEL[s]}
    </span>
  );
}

function OrdersView({
  orders,
  role,
  onOpen,
  tasksLoading = false,
  tasksError = null,
  tasksTotal = orders.length,
  loadingMoreTasks = false,
  onLoadMore,
  onRetryTasks,
}: {
  orders: TaskRecord[];
  role: UserRole;
  onOpen: (id: string) => void;
  tasksLoading?: boolean;
  tasksError?: string | null;
  tasksTotal?: number;
  loadingMoreTasks?: boolean;
  onLoadMore?: () => void;
  onRetryTasks?: () => void;
}) {
  const [tab, setTab] = useState<TaskTab>("all");
  const [ch, setCh] = useState<"all" | PracticeChannel>("all");
  const [q, setQ] = useState("");
  const scoped = useMemo(
    () => (IS_API_MODE ? orders : getVisibleTasks(role, orders) as TaskRecord[]),
    [orders, role]
  );
  const counts = useMemo(() => {
    const c: Partial<Record<TaskTab, number>> = { all: scoped.length };
    FLOW.forEach((s) => { c[s] = scoped.filter((o) => o.status === s).length; });
    return c;
  }, [scoped]);
  const shown = scoped.filter((o) =>
    (tab === "all" || o.status === tab) && (ch === "all" || o.practice === ch) &&
    (!q.trim() || `${o.id} ${o.title} ${o.matter ?? o.matterId ?? ""} ${o.office} ${o.team}`.toLowerCase().includes(q.trim().toLowerCase())));
  const open = scoped.filter(isOpenTask);
  const totalHours = scoped.reduce((s, o) => s + o.hoursLogged, 0);
  const completedCount = scoped.filter((o) => o.status === "approved" || o.status === "filed").length;
  const stats = [
    { label: "Open tasks", value: open.length, f: num, meta: `${scoped.length} total in ${role === "intern" ? "Task Team 1" : role === "hr" ? "HR Scope" : "All Teams"}` },
    { label: "In review", value: scoped.filter((o) => o.status === "in_review").length, f: num, meta: "Pending review" },
    { label: "Hours logged", value: totalHours, f: (n: number) => `${n.toFixed(1)}h`, meta: "Logged this week" },
    { label: "Completion rate", value: (completedCount / Math.max(1, scoped.length)) * 100, f: (n: number) => `${Math.round(n)}%`, meta: `${completedCount} approved or filed` },
  ];
  return (
    <div className="@container flex flex-col gap-4">
      <section aria-label="Task summary" className="grid grid-cols-2 gap-3.5 max-sm:gap-2.5 @[680px]:grid-cols-4">
        {stats.map((s, i) => (
          <motion.div
            key={s.label}
            className={`${i === 0 ? "cb-tile cb-sky" : "cb-pane"} grid min-w-0 content-start gap-1 rounded-xl px-4 py-4 max-sm:p-3.5`}
            initial={{ opacity: 0, y: 26, scale: 0.985 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            transition={{ duration: 0.9, ease: EXPO, delay: 0.1 + i * 0.07 }}
          >
            <p className="cb-muted text-[12px] font-semibold">{s.label}</p>
            <p className="text-[24px] font-semibold leading-[1.1] tracking-[-0.025em] max-sm:text-[22px]"><Count value={s.value} format={s.f} duration={1.1} delay={0.3} /></p>
            <p className="cb-faint text-[12px]">{s.meta}</p>
          </motion.div>
        ))}
      </section>

      <motion.div className="grid gap-3" initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.6, delay: 0.3 }}>
        <div className="cb-noscroll -m-[3px] overflow-x-auto p-[3px]">
          <div className="min-w-max">
            <Segmented tabs label="Task status" items={TASK_TABS} value={tab} onChange={setTab} counts={counts} />
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Practice area">
            {([["all", "All areas"], ["litigation", "Litigation"], ["corporate", "Corporate"], ...(role !== "intern" ? ([["hr", "HR Ops"]] as const) : [])] as const).map(([id, label]) => (
              <button
                key={id}
                type="button"
                aria-pressed={ch === id}
                onClick={() => setCh(id)}
                className={`h-8 rounded-lg px-3 text-[12.5px] font-semibold transition-colors ${ch === id ? "bg-[var(--cb-pill)] text-[var(--cb-on-pill)]" : "cb-muted bg-[var(--cb-glass-2)] shadow-[inset_0_0_0_1px_var(--cb-line)] hover:text-[var(--cb-text)]"}`}
              >
                {label}
              </button>
            ))}
          </div>
          <label className="relative ml-auto min-w-0 flex-[1_1_220px] sm:max-w-[320px]">
            <span className="sr-only">Search tasks</span>
            <Search size={16} className="cb-faint pointer-events-none absolute left-[13px] top-1/2 -translate-y-1/2" aria-hidden="true" />
            <input className="cb-input pl-9 max-md:text-base" placeholder="Task ID, matter, title or office" value={q} onChange={(e) => setQ(e.target.value)} />
          </label>
        </div>
      </motion.div>

      <Land i={4} className="cb-pane overflow-hidden" label="Task table">
        <div className="cb-scroll overflow-x-auto">
          <table className="w-full border-collapse text-[13.5px]">
            <thead>
              <tr className="cb-muted bg-[var(--cb-surface-2)] text-left text-xs">
                <th scope="col" className="whitespace-nowrap border-b border-[var(--cb-line)] py-2.5 pl-4 pr-2.5 font-semibold">Task ID</th>
                <th scope="col" className="whitespace-nowrap border-b border-[var(--cb-line)] px-2.5 py-2.5 font-semibold">Assignment &amp; Matter</th>
                <th scope="col" className="hidden whitespace-nowrap border-b border-[var(--cb-line)] px-3 py-2.5 font-semibold @[980px]:table-cell">Team</th>
                <th scope="col" className="hidden whitespace-nowrap border-b border-[var(--cb-line)] px-3 py-2.5 font-semibold @[880px]:table-cell">Practice</th>
                <th scope="col" className="whitespace-nowrap border-b border-[var(--cb-line)] px-2.5 py-2.5 text-right font-semibold max-md:hidden">Hours</th>
                <th scope="col" className="whitespace-nowrap border-b border-[var(--cb-line)] px-2.5 py-2.5 text-right font-semibold">Due</th>
                <th scope="col" className="whitespace-nowrap border-b border-[var(--cb-line)] py-2.5 pl-2.5 pr-4 font-semibold max-sm:hidden">Status</th>
              </tr>
            </thead>
            <tbody key={`${role}-${tab}-${ch}`}>
              {shown.map((o, i) => (
                <motion.tr
                  key={o.id}
                  tabIndex={0}
                  aria-label={`Task ${o.id}, ${o.title}, ${STATUS_LABEL[o.status]}`}
                  onClick={() => onOpen(o.id)}
                  onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onOpen(o.id); } }}
                  className="cb-row cursor-pointer border-b border-[var(--cb-line)] last:border-b-0 focus-visible:outline-offset-[-2px]"
                  initial={{ opacity: 0, y: 10 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ duration: 0.5, ease: [0.22, 1, 0.36, 1], delay: Math.min(i, 10) * 0.035 + 0.1 }}
                >
                  <td className="h-[52px] whitespace-nowrap py-1.5 pl-4 pr-2.5 font-semibold tracking-[.01em]">{o.id}</td>
                  <td className="max-w-[235px] px-2.5 py-2 @[980px]:max-w-[320px]">
                    <span className="flex min-w-0 items-center gap-2.5 leading-[1.3]">
                      <Avatar m={{ initials: initialsOf(o.title), name: o.title, hue: o.hue ?? 206 }} size={28} />
                      <span className="min-w-0"><b className="block truncate font-semibold">{o.title}</b><small className="cb-faint block truncate text-xs"><span className="@[880px]:hidden">{PRACTICE_LABEL[o.practice]} · </span>{o.matter ?? o.matterId ?? o.team} · {o.office}</small></span>
                    </span>
                  </td>
                  <td className="cb-muted hidden whitespace-nowrap px-3 py-1.5 @[980px]:table-cell">{o.team}</td>
                  <td className="hidden whitespace-nowrap px-3 py-1.5 @[880px]:table-cell">
                    <span className="cb-muted inline-flex items-center gap-1.5">{o.practice === "litigation" ? <Globe size={15} aria-hidden="true" /> : <Store size={15} aria-hidden="true" />}{PRACTICE_LABEL[o.practice]}</span>
                  </td>
                  <td className="whitespace-nowrap px-2.5 py-1.5 text-right max-md:hidden">{o.hoursLogged.toFixed(1)}h</td>
                  <td className="whitespace-nowrap px-2.5 py-1.5 text-right text-[12.5px] font-semibold">{o.due}<span className="block text-left sm:hidden"><StatusDot s={o.status} /></span></td>
                  <td className="whitespace-nowrap py-1.5 pl-2.5 pr-4 max-sm:hidden"><StatusDot s={o.status} /></td>
                </motion.tr>
              ))}
            </tbody>
          </table>
          {tasksLoading && !orders.length ? (
            <div className="cb-muted grid place-items-center gap-1.5 px-4 py-14 text-center">
              <span>Loading tasks...</span>
            </div>
          ) : tasksError && !orders.length ? (
            <div role="alert" className="cb-muted grid place-items-center gap-2.5 px-4 py-14 text-center">
              <span className="text-[var(--cb-down)]">{tasksError}</span>
              {onRetryTasks && (
                <button type="button" onClick={onRetryTasks} className="cb-btn cb-btn-sm">Retry</button>
              )}
            </div>
          ) : !shown.length ? (
            <div className="cb-muted grid place-items-center gap-1.5 px-4 py-14 text-center">
              <b className="font-semibold text-[var(--cb-text)]">No tasks match</b>
              <span>Try another status or clear the search.</span>
            </div>
          ) : null}
        </div>
        {orders.length < tasksTotal && onLoadMore && (
          <div className="flex items-center justify-between border-t border-[var(--cb-line)] px-4 py-3 text-[12.5px]">
            <span className="cb-faint">
              Showing {orders.length.toLocaleString()} of {tasksTotal.toLocaleString()} tasks
            </span>
            <button
              type="button"
              disabled={loadingMoreTasks}
              onClick={onLoadMore}
              className="cb-btn cb-btn-sm"
            >
              {loadingMoreTasks ? "Loading..." : "Load more"}
            </button>
          </div>
        )}
      </Land>
    </div>
  );
}

/** A side sheet that floats inside the window, like a drawer card. */
function Sheet({ open, onClose, title, children, footer }: { open: boolean; onClose: () => void; title: ReactNode; children: ReactNode; footer?: ReactNode }) {
  const closeRef = useRef<HTMLButtonElement>(null);
  const back = useRef<HTMLElement | null>(null);
  useEffect(() => {
    if (!open) return;
    back.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const t = window.setTimeout(() => closeRef.current?.focus(), 60);
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => { window.clearTimeout(t); window.removeEventListener("keydown", onKey); back.current?.focus(); };
  }, [open, onClose]);
  return (
    <AnimatePresence>
      {open && (
        <div className="fixed inset-0 z-[70]">
          <motion.div className="absolute inset-0 bg-black/50 [.cb[data-theme=dark]_&]:bg-black/65" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.2 }} onClick={onClose} />
          <motion.div
            role="dialog"
            aria-modal="true"
            aria-label={typeof title === "string" ? title : "Details"}
            className="cb-float absolute bottom-3 right-3 top-3 flex w-[min(460px,calc(100vw-24px))] flex-col overflow-hidden rounded-xl max-sm:inset-0 max-sm:w-full max-sm:rounded-none"
            initial={{ x: "105%" }}
            animate={{ x: 0 }}
            exit={{ x: "105%" }}
            transition={{ duration: 0.55, ease: EXPO }}
          >
            <div className="flex items-center gap-2.5 border-b border-[var(--cb-line)] px-[22px] py-5">
              <h2 className="text-[22px] font-bold tracking-[-0.02em]">{title}</h2>
              <button ref={closeRef} type="button" onClick={onClose} aria-label="Close" className="cb-muted ml-auto grid h-9 w-9 place-items-center rounded-full transition-colors hover:bg-[var(--cb-well)] hover:text-[var(--cb-text)]"><X size={18} aria-hidden="true" /></button>
            </div>
            <div className="cb-scroll grid flex-1 content-start gap-[18px] overflow-y-auto p-[22px]">{children}</div>
            {footer && <div className="flex items-center justify-end gap-2 border-t border-[var(--cb-line)] px-[22px] py-3.5 max-sm:pb-[max(14px,env(safe-area-inset-bottom))]">{footer}</div>}
          </motion.div>
        </div>
      )}
    </AnimatePresence>
  );
}

function OrderSheet({ order, onClose, onAdvance, onAskPhilco }: { order: TaskRecord | null; onClose: () => void; onAdvance: (id: string) => void; onAskPhilco?: (prompt: string) => void }) {
  const [held, setHeld] = useState<TaskRecord | null>(order);
  useEffect(() => { if (order) setHeld(order); }, [order]);
  const o = order ?? held;
  const reach = o ? FLOW.indexOf(o.status) : 0;
  const next = o ? FLOW[reach + 1] : undefined;
  return (
    <Sheet
      open={!!order}
      onClose={onClose}
      title={o ? `${o.id} · ${o.team}` : "Task"}
      footer={o && (
        <div className="flex w-full items-center justify-between gap-2">
          {onAskPhilco ? (
            <button
              type="button"
              className="cb-btn"
              onClick={() => {
                onClose();
                onAskPhilco(`Give me complete details for ${o.id}: ${o.title}`);
              }}
            >
              <MessageSquare size={15} aria-hidden="true" />
              Ask Philco
            </button>
          ) : <span />}
          {next ? (
            <button type="button" className="cb-btn cb-btn-ink" onClick={() => onAdvance(o.id)}>Mark as {STATUS_LABEL[next].toLowerCase()}</button>
          ) : (
            <button type="button" className="cb-btn cb-btn-ink" onClick={onClose}>Done</button>
          )}
        </div>
      )}
    >
      {o && (
        <>
          <div className="space-y-1">
            <h3 className="text-[16px] font-semibold tracking-[-0.01em]">{o.title}</h3>
            <p className="cb-muted text-[13px]">{o.summary}</p>
          </div>
          <div className="cb-faint flex flex-wrap items-center gap-x-3 gap-y-1 text-[12.5px]">
            <StatusDot s={o.status} /><span>Due {o.due}</span>
            <span className="inline-flex items-center gap-1.5">{o.matter ?? o.matterId ?? o.team} · {PRACTICE_LABEL[o.practice]}</span>
          </div>
          <ol className="relative m-0 grid list-none grid-cols-5 p-0" aria-label={`Workflow: ${STATUS_LABEL[o.status]}`}>
            <span className="cb-well absolute left-[10%] right-[10%] top-[13px] h-[3px] rounded-full" aria-hidden="true">
              <motion.span className="block h-full origin-left rounded-full bg-[var(--cb-primary)]" initial={{ scaleX: 0 }} animate={{ scaleX: reach / 4 }} transition={{ duration: 0.8, ease: EXPO, delay: 0.25 }} />
            </span>
            {FLOW.map((s, i) => {
              const done = i <= reach;
              return (
                <li key={s} className="relative grid justify-items-center gap-1.5 text-center" aria-current={i === reach ? "step" : undefined}>
                  <motion.span
                    className={`grid h-7 w-7 place-items-center rounded-full text-[11px] font-bold ${done ? "bg-[var(--cb-pill)] text-[var(--cb-on-pill)]" : "bg-[var(--cb-surface)] shadow-[inset_0_0_0_1.5px_var(--cb-line-2)] cb-faint"}`}
                    initial={false}
                    animate={{ scale: i === reach ? [0.7, 1.12, 1] : 1 }}
                    transition={{ duration: 0.6, ease: BACK, delay: 0.25 + i * 0.08 }}
                  >
                    {done ? <Check size={14} strokeWidth={2.6} aria-hidden="true" /> : i + 1}
                  </motion.span>
                  <span className={`text-[11px] ${i === reach ? "font-semibold" : "cb-faint"}`}>{STATUS_LABEL[s]}</span>
                </li>
              );
            })}
          </ol>
          <section className="grid gap-3 border-t border-[var(--cb-line)] pt-[18px]" aria-label="Execution steps">
            <h3 className="text-[15px] font-semibold">Required Steps</h3>
            <ol className="m-0 grid list-none gap-2.5 p-0 text-[13px]">
              {o.steps.map((step, idx) => (
                <li key={step} className="flex min-w-0 gap-2.5">
                  <span className="cb-well grid h-5 w-5 flex-none place-items-center rounded-full text-[11px] font-bold">{idx + 1}</span>
                  <span className="cb-muted min-w-0 flex-1 break-words [overflow-wrap:anywhere] leading-[1.45]">{step}</span>
                </li>
              ))}
            </ol>
            <div className="flex flex-wrap gap-1.5 pt-1">
              {o.resources.map((res) => (
                <span key={res} className="cb-well max-w-full break-words [overflow-wrap:anywhere] rounded-md px-2.5 py-1 text-[11.5px] font-medium">{res}</span>
              ))}
            </div>
          </section>
          <section className="grid grid-cols-2 gap-3" aria-label="Assignment details">
            <div className="cb-well rounded-[14px] p-3.5"><h3 className="cb-faint mb-1 text-xs font-semibold">Reviewer</h3><p className="text-[13px]">{o.reviewer}<br /><span className="cb-muted">{o.office} office</span></p></div>
            <div className="cb-well rounded-[14px] p-3.5"><h3 className="cb-faint mb-1 text-xs font-semibold">Time Logged</h3><p className="text-[13px]">{o.hoursLogged.toFixed(1)} hrs<br /><span className="cb-muted">{o.team}</span></p></div>
          </section>
          <section className="grid gap-3 border-t border-[var(--cb-line)] pt-[18px]" aria-label="Activity">
            <h3 className="text-[15px] font-semibold">Activity</h3>
            <ol className="m-0 grid list-none gap-3 p-0">
              <AnimatePresence initial={false}>
                {[...o.history].reverse().map((h) => (
                  <motion.li key={h.status} layout className="flex gap-3" initial={{ opacity: 0, x: -10 }} animate={{ opacity: 1, x: 0 }} transition={{ duration: 0.45, ease: [0.22, 1, 0.36, 1] }}>
                    <span className="mt-1.5 h-2 w-2 flex-none rounded-full" style={{ background: STATUS_DOT[h.status] }} aria-hidden="true" />
                    <span className="grid"><b className="text-[13.5px] font-semibold">{h.status === "assigned" ? "Task assigned" : `Marked as ${STATUS_LABEL[h.status].toLowerCase()}`}</b><small className="cb-faint text-xs">{relTime(h.ago)} · {h.by}</small></span>
                  </motion.li>
                ))}
              </AnimatePresence>
            </ol>
          </section>
        </>
      )}
    </Sheet>
  );
}

/* =========================================================================
   Settings
   ========================================================================= */
type SetTab = "profile" | "store" | "notifications" | "team";
const SET_TABS: { id: SetTab; label: string }[] = [
  { id: "profile", label: "Profile" },
  { id: "store", label: "Firm" },
  { id: "notifications", label: "Notifications" },
  { id: "team", label: "Team" },
];
type NotifyKey = "orders" | "stock" | "messages" | "weekly" | "marketing";
const NOTIFY: { id: NotifyKey; label: string; desc: string }[] = [
  { id: "orders", label: "Task assignments", desc: "A ping when a new task or docket item is assigned to your queue." },
  { id: "stock", label: "Filing deadlines", desc: "When a statutory or matter cutoff is within 48 hours." },
  { id: "messages", label: "Review notes", desc: "New comments from supervising associates, partners, or HR." },
  { id: "weekly", label: "Weekly utilization", desc: "Hours logged, realized fees, and SLA report every Monday at 8 AM." },
  { id: "marketing", label: "Practice bulletins", desc: "Updates to citation standards, templates, and compliance policies." },
];
const ZONES: [string, string][] = [
  ["Asia/Kolkata", "India Standard Time, Mumbai / Bengaluru (IST)"],
  ["Asia/Singapore", "Singapore Standard Time (SGT)"],
  ["Europe/London", "United Kingdom, London (GMT/BST)"],
  ["America/New_York", "Eastern Time, New York (EST)"],
];
const ROLES = [
  { value: "Manager", label: "Manager · Full Access", team: "Management" },
  { value: "HR", label: "HR · Partial Access", team: "HR Operations" },
  { value: "Intern", label: "Intern · Task Team 1 Only", team: "Task Team 1" },
] as const;
const ROLE_DISPLAY: Record<UserRole, string> = {
  manager: "Manager",
  hr: "HR",
  intern: "Intern",
};
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;
const CALM: [number, number, number, number] = [0.22, 1, 0.36, 1];

interface Shop { street: string; city: string; hours: string }
interface SetDraft {
  name: string; email: string; store: string; currency: string; timezone: string;
  notify: Record<NotifyKey, boolean>;
  shops: { main: Shop; harbor: Shop };
}
interface Mate { name: string; email: string; role: string; team?: string; hue: number; seeded?: boolean }

function Switch({ on, onChange, label }: { on: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={on}
      aria-label={label}
      onClick={() => onChange(!on)}
      className={`relative inline-flex h-7 w-12 flex-none items-center rounded-full p-[3px] transition-colors duration-300 ${on ? "bg-[var(--cb-pill)]" : "bg-[var(--cb-line-2)]"}`}
    >
      <motion.span
        aria-hidden="true"
        className={`block h-[22px] w-[22px] rounded-full shadow-[0_1px_3px_rgba(0,0,0,.2)] ${on ? "bg-[var(--cb-on-pill)]" : "bg-white"}`}
        initial={false}
        animate={{ x: on ? 20 : 0 }}
        transition={{ duration: 0.4, ease: CALM }}
      />
    </button>
  );
}

function Field({ label, children, hint, err, wide = false }: { label: string; children: ReactNode; hint?: string; err?: string | null; wide?: boolean }) {
  return (
    <label className={`grid min-w-0 gap-1.5 ${wide ? "sm:col-span-2" : ""}`}>
      <span className="cb-muted text-[12.5px] font-semibold">{label}</span>
      {children}
      {err ? <span className="text-[12px] font-semibold text-[var(--cb-down)]">{err}</span> : hint ? <span className="cb-faint text-[12px]">{hint}</span> : null}
    </label>
  );
}

function SetCard({ i, title, sub, children, action }: { i: number; title: string; sub: string; children: ReactNode; action?: ReactNode }) {
  return (
    <motion.section
      aria-label={title}
      className="cb-pane grid gap-[18px] p-4 sm:px-[22px] sm:py-5"
      initial={{ opacity: 0, y: 16 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.7, ease: CALM, delay: 0.05 + i * 0.07 }}
    >
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="text-[17px] font-semibold tracking-[-0.01em]">{title}</h2>
          <p className="cb-faint mt-0.5 text-[13px]">{sub}</p>
        </div>
        {action}
      </header>
      {children}
    </motion.section>
  );
}

function Row({ title, desc, children, id }: { title: string; desc: string; children: ReactNode; id?: string }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-3">
      <span className="grid min-w-0 flex-1 basis-[220px] gap-px">
        <b id={id} className="font-semibold">{title}</b>
        <small className="cb-faint text-[12.5px]">{desc}</small>
      </span>
      {children}
    </div>
  );
}

const INPUT = "cb-input";

function SettingsView({ owner, ownerEmail, role, store, currency, onCurrency, onSave, onAccountUpdate, toast }: {
  owner: string; ownerEmail: string; role: UserRole; store: string;
  currency: BillingCurrency; onCurrency: (c: BillingCurrency) => void;
  onSave: (v: { name: string; store: string }) => void;
  onAccountUpdate?: (account: AuthAccount) => void;
  toast: (t: string) => void;
}) {
  const [tab, setTab] = useState<SetTab>("profile");
  const roleLabel = ROLE_DISPLAY[role];
  const seed = useCallback((): SetDraft => ({
    name: owner, email: ownerEmail, store, currency, timezone: "Asia/Kolkata",
    notify: { orders: true, stock: true, messages: true, weekly: true, marketing: false },
    shops: {
      main: { street: "Express Towers, 14th Floor, Nariman Point", city: "Mumbai, MH 400021", hours: "Mon–Fri, 9:30 AM – 6:30 PM IST" },
      harbor: { street: "Prestige Meridian, MG Road", city: "Bengaluru, KA 560001", hours: "Mon–Fri, 9:30 AM – 6:30 PM IST" },
    },
  }), [owner, ownerEmail, store, currency]);
  const [saved, setSaved] = useState<SetDraft>(seed);
  const [draft, setDraft] = useState<SetDraft>(seed);
  const [errs, setErrs] = useState<{ email?: string; store?: string }>({});
  useEffect(() => {
    setSaved((s) => ({ ...s, name: owner, email: ownerEmail, store, currency }));
    setDraft((d) => ({ ...d, name: owner, email: ownerEmail, store, currency }));
  }, [owner, ownerEmail, store, currency]);
  const dirty = JSON.stringify(draft) !== JSON.stringify(saved);
  const set = <K extends keyof SetDraft>(k: K, v: SetDraft[K]) => setDraft((d) => ({ ...d, [k]: v }));
  const setShop = (k: "main" | "harbor", f: keyof Shop, v: string) => setDraft((d) => ({ ...d, shops: { ...d.shops, [k]: { ...d.shops[k], [f]: v } } }));

  const save = () => {
    const e: { email?: string; store?: string } = {};
    if (!EMAIL_RE.test(draft.email.trim())) e.email = "Enter an email like name@philco.co";
    if (!draft.store.trim()) e.store = "Your firm needs a name";
    setErrs(e);
    if (e.email || e.store) {
      const go = e.email ? "profile" : "store";
      setTab(go);
      toast("Check the highlighted field");
      window.setTimeout(() => document.getElementById(e.email ? "cb-set-email" : "cb-set-store")?.focus(), 80);
      return;
    }
    const next = { ...draft, name: draft.name.trim() || saved.name, email: draft.email.trim(), store: draft.store.trim() };
    setSaved(next);
    setDraft(next);
    if (next.currency === "INR" || next.currency === "USD") onCurrency(next.currency);
    onSave({ name: next.name, store: next.store });
    toast("Settings saved");
  };
  const discard = () => { setDraft(saved); setErrs({}); toast("Changes discarded"); };

  const [mates, setMates] = useState<Mate[]>([]);
  const [matesLoading, setMatesLoading] = useState(false);
  const [matesError, setMatesError] = useState<string | null>(null);

  const loadMates = useCallback(async () => {
    if (role !== "manager" && role !== "hr") {
      setMates([]);
      return;
    }
    setMatesLoading(true);
    try {
      const accounts = await philcoApi.listAccounts();
      const activeMates: Mate[] = accounts.map((a, idx) => ({
        name: a.email.toLowerCase() === ownerEmail.toLowerCase() ? owner : a.displayName,
        email: a.email,
        role: a.title.split(" · ")[0] ?? ROLE_DISPLAY[a.role],
        team: a.team,
        hue: [206, 162, 12, 181, 330][idx % 5] ?? 206,
        seeded: !IS_API_MODE && ["manager@philco.co", "hr@philco.co", "intern@philco.co"].includes(a.email.toLowerCase()),
      }));
      activeMates.sort((a, b) =>
        a.email.toLowerCase() === ownerEmail.toLowerCase() ? -1 : b.email.toLowerCase() === ownerEmail.toLowerCase() ? 1 : 0
      );
      setMates(activeMates);
      setMatesError(null);
    } catch (err) {
      setMatesError(err instanceof Error ? err.message : "Could not load team accounts.");
    } finally {
      setMatesLoading(false);
    }
  }, [owner, ownerEmail, role]);

  useEffect(() => {
    void loadMates();
    const sync = () => { void loadMates(); };
    window.addEventListener(AUTH_SYNC_EVENT, sync);
    return () => window.removeEventListener(AUTH_SYNC_EVENT, sync);
  }, [loadMates]);

  const [invite, setInvite] = useState({ email: "", displayName: "", role: "Intern", password: "" });
  const [invErr, setInvErr] = useState<string | null>(null);
  const SEATS = 20;
  const canManageTeam = role === "hr" || (IS_API_MODE && role === "manager");
  const sendInvite = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!canManageTeam) {
      setInvErr("Only HR Operations or Managers can create user logins.");
      return;
    }
    if (mates.length >= SEATS) {
      setInvErr(`Your plan has ${SEATS} seats`);
      return;
    }
    if (IS_API_MODE && !invite.password.trim()) {
      setInvErr("Enter a password for the new account.");
      return;
    }
    const roleMeta = ROLES.find((r) => r.value === invite.role) ?? ROLES[2];
    try {
      const res = await philcoApi.createUser({
        creatorRole: role,
        email: invite.email,
        roleLabel: roleMeta.value,
        displayName: invite.displayName,
        starterTeam: roleMeta.team,
        password: IS_API_MODE ? invite.password : (invite.password.trim() || "demo"),
      });
      if (res.error) {
        setInvErr(res.error);
        return;
      }
      setInvErr(null);
      await loadMates();
      setInvite({ email: "", displayName: "", role: "Intern", password: "" });
      toast(`ID created for ${res.account?.email} (${roleMeta.value})`);
    } catch (err) {
      setInvErr(err instanceof Error ? err.message : "Could not create login ID.");
    }
  };
  const [pwForm, setPwForm] = useState({ current: "", next: "", confirm: "" });
  const [pwErr, setPwErr] = useState<string | null>(null);
  const submitPasswordChange = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!pwForm.current) {
      setPwErr("Enter your current password.");
      return;
    }
    if (pwForm.next.length < 4) {
      setPwErr("New password must be at least 4 characters.");
      return;
    }
    if (pwForm.next !== pwForm.confirm) {
      setPwErr("New password and confirmation do not match.");
      return;
    }
    try {
      const res = await philcoApi.changePassword({
        email: IS_API_MODE ? undefined : ownerEmail,
        currentPassword: pwForm.current,
        newPassword: pwForm.next,
      });
      if (res.error) {
        setPwErr(res.error);
        return;
      }
      if (res.account) {
        onAccountUpdate?.(res.account);
      }
      setPwErr(null);
      setPwForm({ current: "", next: "", confirm: "" });
      toast("Password updated successfully");
    } catch (err) {
      setPwErr(err instanceof Error ? err.message : "Could not update password.");
    }
  };

  const allowedTabs = role === "intern" ? SET_TABS.filter((t) => t.id === "profile" || t.id === "notifications") : SET_TABS;
  useEffect(() => {
    if (!allowedTabs.some((t) => t.id === tab)) setTab("profile");
  }, [role, allowedTabs, tab]);

  return (
    <div className="grid gap-4 pb-2">
      <div className="cb-noscroll -mx-1 overflow-x-auto px-1 py-0.5">
        <Segmented<SetTab> items={allowedTabs} value={tab} onChange={setTab} label="Settings sections" tabs />
      </div>
      <AnimatePresence mode="wait" initial={false}>
        <motion.div
          key={tab}
          role="tabpanel"
          aria-label={SET_TABS.find((t) => t.id === tab)?.label}
          className="grid gap-4"
          initial={{ opacity: 0, y: 8 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -6, transition: { duration: 0.18 } }}
          transition={{ duration: 0.45, ease: CALM }}
        >
          {tab === "profile" && (
            <>
              <SetCard i={0} title="Your profile" sub="How you appear to your team and on matter notes.">
                <div className="flex items-center gap-3.5">
                  <Avatar m={{ initials: initialsOf(draft.name) || "MR", name: draft.name, hue: 206 }} size={56} />
                  <span className="grid min-w-0"><b className="truncate text-[16px] font-semibold">{draft.name || " "}</b><small className="cb-faint text-[12.5px]">{roleLabel} · {saved.store}</small></span>
                </div>
                <div className="grid gap-3.5 sm:grid-cols-2">
                  <Field label="Full name"><input className={INPUT} value={draft.name} maxLength={60} autoComplete="name" onChange={(e) => set("name", e.target.value)} /></Field>
                  <Field label="Email" hint="Sign-in ID is provisioned by HR Operations.">
                    <input id="cb-set-email" className={`${INPUT} cb-muted`} type="email" value={ownerEmail} readOnly aria-readonly="true" />
                  </Field>
                  <Field label="Role" hint="Role clearance is managed by firm administration."><input className={`${INPUT} cb-muted`} value={roleLabel} readOnly aria-readonly="true" /></Field>
                </div>
              </SetCard>
              <SetCard i={1} title="Change Password" sub={`Update the sign-in password for ${ownerEmail}.`}>
                <form onSubmit={submitPasswordChange} noValidate className="grid gap-3.5">
                  <div className="grid gap-3.5 sm:grid-cols-3">
                    <Field label="Current password">
                      <input
                        id="cb-pw-current"
                        className={INPUT}
                        type="password"
                        value={pwForm.current}
                        autoComplete="current-password"
                        placeholder="••••••••"
                        onChange={(e) => {
                          setPwForm((p) => ({ ...p, current: e.target.value }));
                          if (pwErr) setPwErr(null);
                        }}
                      />
                    </Field>
                    <Field label="New password">
                      <input
                        id="cb-pw-new"
                        className={INPUT}
                        type="password"
                        value={pwForm.next}
                        autoComplete="new-password"
                        placeholder="Min 4 characters"
                        onChange={(e) => {
                          setPwForm((p) => ({ ...p, next: e.target.value }));
                          if (pwErr) setPwErr(null);
                        }}
                      />
                    </Field>
                    <Field label="Confirm new password">
                      <input
                        id="cb-pw-confirm"
                        className={INPUT}
                        type="password"
                        value={pwForm.confirm}
                        autoComplete="new-password"
                        placeholder="Re-enter new password"
                        onChange={(e) => {
                          setPwForm((p) => ({ ...p, confirm: e.target.value }));
                          if (pwErr) setPwErr(null);
                        }}
                      />
                    </Field>
                  </div>
                  {pwErr && (
                    <p role="alert" className="text-[12.5px] font-semibold text-[var(--cb-down)]">
                      {pwErr}
                    </p>
                  )}
                  <div className="flex justify-end">
                    <button type="submit" className="cb-btn cb-btn-ink">
                      Update password
                    </button>
                  </div>
                </form>
              </SetCard>
            </>
          )}

          {tab === "store" && (
            <>
              <SetCard i={0} title="Firm details" sub="Shown on matter memos, engagement letters, and the workspace header.">
                <div className="grid gap-3.5 sm:grid-cols-2">
                  <Field label="Firm / Workspace name" err={errs.store} wide>
                    <input id="cb-set-store" className={INPUT} value={draft.store} maxLength={40} aria-invalid={!!errs.store}
                      onChange={(e) => { set("store", e.target.value); if (errs.store && e.target.value.trim()) setErrs((x) => ({ ...x, store: undefined })); }} />
                  </Field>
                  <Field label="Billing currency">
                    <select className={INPUT} value={draft.currency} onChange={(e) => set("currency", e.target.value)}>
                      <option value="INR">Indian Rupee (INR)</option><option value="USD">US Dollar (USD)</option>
                    </select>
                  </Field>
                  <Field label="Primary time zone">
                    <select className={INPUT} value={draft.timezone} onChange={(e) => set("timezone", e.target.value)}>
                      {ZONES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                    </select>
                  </Field>
                </div>
              </SetCard>
              <SetCard i={1} title="Practice offices" sub="Primary Indian chambers and regional desks.">
                <div className="grid gap-4 md:grid-cols-2">
                  {([["main", "Mumbai Chambers"], ["harbor", "Bengaluru Office"]] as const).map(([k, name]) => (
                    <fieldset key={k} className="grid min-w-0 gap-3 rounded-[16px] bg-[var(--cb-glass-2)] p-3.5 shadow-[inset_0_0_0_1px_var(--cb-line)]">
                      <legend className="sr-only">{name}</legend>
                      <b className="flex items-center gap-2 text-[14px] font-semibold"><Store size={16} aria-hidden="true" className="cb-muted" />{name}</b>
                      <Field label="Street address"><input className={INPUT} value={draft.shops[k].street} onChange={(e) => setShop(k, "street", e.target.value)} /></Field>
                      <Field label="City and postal"><input className={INPUT} value={draft.shops[k].city} onChange={(e) => setShop(k, "city", e.target.value)} /></Field>
                      <Field label="Office hours"><input className={INPUT} value={draft.shops[k].hours} onChange={(e) => setShop(k, "hours", e.target.value)} /></Field>
                    </fieldset>
                  ))}
                </div>
              </SetCard>
            </>
          )}

          {tab === "notifications" && (
            <SetCard i={0} title="Email me about" sub="Sent to the email on your profile.">
              <ul className="m-0 grid list-none p-0">
                {NOTIFY.map((n) => (
                  <li key={n.id} className="border-b border-[var(--cb-line)] py-3.5 first:pt-0 last:border-b-0 last:pb-0">
                    <Row title={n.label} desc={n.desc}>
                      <Switch on={draft.notify[n.id]} label={n.label} onChange={(v) => set("notify", { ...draft.notify, [n.id]: v })} />
                    </Row>
                  </li>
                ))}
              </ul>
            </SetCard>
          )}

          {tab === "team" && role !== "intern" && (
            <SetCard
              i={0}
              title={role === "hr" ? "Team & ID Provisioning" : "Team Directory"}
              sub={
                role === "hr"
                  ? `${mates.length} of ${SEATS} seats active · IDs created here can sign in immediately from the Login page`
                  : `${mates.length} of ${SEATS} seats active · Only HR Operations can create or remove IDs`
              }
            >
              <div className="cb-well h-2 overflow-hidden rounded-full" role="img" aria-label={`${mates.length} of ${SEATS} seats used`}>
                <motion.span className="block h-full origin-left rounded-full bg-[var(--cb-primary)]" initial={{ scaleX: 0 }} animate={{ scaleX: mates.length / SEATS }} transition={{ duration: 0.8, ease: CALM }} />
              </div>
              {canManageTeam && (
                <form onSubmit={sendInvite} noValidate className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-[minmax(0,1fr)_minmax(0,0.9fr)_minmax(0,220px)_minmax(0,0.85fr)_auto] sm:items-start">
                  <Field label="Work email" err={invErr}>
                    <input className={INPUT} type="email" placeholder="reva@philco.co" value={invite.email} aria-invalid={!!invErr} autoComplete="off" onChange={(e) => { setInvite((x) => ({ ...x, email: e.target.value })); if (invErr) setInvErr(null); }} />
                  </Field>
                  <Field label="Full name (optional)">
                    <input className={INPUT} type="text" placeholder="Reva Sharma" value={invite.displayName} autoComplete="off" onChange={(e) => setInvite((x) => ({ ...x, displayName: e.target.value }))} />
                  </Field>
                  <Field
                    label="Dashboard access"
                    hint={`Scope: ${ROLES.find((r) => r.value === invite.role)?.team ?? "Task Team 1"}`}
                  >
                    <select className={INPUT} value={invite.role} onChange={(e) => setInvite((x) => ({ ...x, role: e.target.value }))}>
                      {ROLES.filter((r) => role === "manager" || r.value === "Intern").map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
                    </select>
                  </Field>
                  <Field label="Password" hint={IS_API_MODE ? "Required (min 8 chars)." : "Enter initial password."}>
                    <input className={INPUT} type="password" placeholder="••••••••" value={invite.password} autoComplete="new-password" onChange={(e) => setInvite((x) => ({ ...x, password: e.target.value }))} />
                  </Field>
                  <button type="submit" className="cb-btn cb-btn-ink lg:mt-[25px] justify-self-start"><Plus size={16} aria-hidden="true" />Create ID</button>
                </form>
              )}
              {matesLoading && !mates.length && (
                <p className="cb-muted py-4 text-[13px]">Loading team accounts...</p>
              )}
              {matesError && (
                <p role="alert" className="text-[13px] text-[var(--cb-down)]">{matesError}</p>
              )}
              <ul className="m-0 grid list-none gap-0 p-0">
                <AnimatePresence initial={false}>
                  {mates.map((m) => {
                    const you = m.email.toLowerCase() === ownerEmail.toLowerCase();
                    return (
                      <motion.li
                        key={m.email}
                        layout
                        className="flex flex-wrap items-center gap-3 border-b border-[var(--cb-line)] py-3 last:border-b-0"
                        initial={{ opacity: 0, y: 8 }}
                        animate={{ opacity: 1, y: 0 }}
                        exit={{ opacity: 0, transition: { duration: 0.2 } }}
                        transition={{ duration: 0.45, ease: CALM }}
                      >
                        <Avatar m={{ initials: initialsOf(m.name) || "MV", name: m.name, hue: m.hue }} size={36} />
                        <span className="grid min-w-0 flex-1 basis-[160px]">
                          <b className="truncate font-semibold">{m.name}{you ? <span className="cb-well ml-2 rounded-full px-2 py-0.5 text-[11px]">You</span> : null}</b>
                          <small className="cb-faint truncate text-[12.5px]">{m.email}{m.team ? ` · ${m.team}` : ""}</small>
                        </span>
                        {you || m.seeded || !canManageTeam ? (
                          <span className="cb-muted text-[13px] font-semibold">{m.role}</span>
                        ) : (
                          <span className="flex items-center gap-2">
                            <span className="cb-well rounded-full px-2.5 py-1 text-[12px] font-semibold">{m.role}</span>
                            <button
                              type="button"
                              aria-label={`Remove ${m.email}`}
                              onClick={async () => {
                                try {
                                  await philcoApi.revokeUser(role, m.email);
                                  await loadMates();
                                  toast(`${m.email} removed`);
                                } catch (err) {
                                  toast(err instanceof Error ? err.message : `Could not remove ${m.email}`);
                                }
                              }}
                              className="cb-muted grid h-9 w-9 place-items-center rounded-full hover:bg-[var(--cb-well)] hover:text-[var(--cb-text)]"
                            >
                              <X size={16} aria-hidden="true" />
                            </button>
                          </span>
                        )}
                      </motion.li>
                    );
                  })}
                </AnimatePresence>
              </ul>
            </SetCard>
          )}
        </motion.div>
      </AnimatePresence>

      <AnimatePresence>
        {dirty && (
          <motion.div
            role="region"
            aria-label="Unsaved changes"
            className="cb-float sticky bottom-[96px] z-20 flex items-center gap-2 rounded-full p-1.5 pl-4 lg:bottom-3"
            initial={{ opacity: 0, y: 40 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 30, transition: { duration: 0.25 } }}
            transition={{ duration: 0.5, ease: CALM }}
          >
            <span className="min-w-0 flex-1 truncate text-[13.5px] font-semibold">You have unsaved changes</span>
            <button type="button" className="cb-btn cb-btn-ghost cb-btn-sm" onClick={discard}>Discard</button>
            <button type="button" className="cb-btn cb-btn-ink cb-btn-sm" onClick={save}>Save</button>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

/* =========================================================================
   The nav
   ========================================================================= */
type View =
  | "dashboard" | "orders" | "products" | "customers" | "feedback" | "messages" | "email"
  | "analytics" | "automations" | "integrations" | "workspace" | "settings" | "help" | "philco-log";

interface NavItem { id: View; label: string; icon: LucideIcon }
const PAGES: Record<View, NavItem> = {
  dashboard: { id: "dashboard", label: "Overview", icon: LayoutGrid },
  orders: { id: "orders", label: "Task Table", icon: Kanban },
  products: { id: "products", label: "Matters", icon: Package },
  customers: { id: "customers", label: "Clients", icon: Users },
  feedback: { id: "feedback", label: "Review Notes", icon: MessageSquareHeart },
  messages: { id: "messages", label: "Messages", icon: MessageSquare },
  email: { id: "email", label: "Briefings", icon: Mail },
  analytics: { id: "analytics", label: "Utilization", icon: ChartColumn },
  automations: { id: "automations", label: "Workflows", icon: Zap },
  integrations: { id: "integrations", label: "Integrations", icon: Plug },
  workspace: { id: "workspace", label: "Dockets", icon: Kanban },
  settings: { id: "settings", label: "Settings", icon: Settings },
  help: { id: "help", label: "Handbook", icon: CircleHelp },
  "philco-log": { id: "philco-log", label: "Philco Activity", icon: ShieldCheck },
};
const TITLES: Record<View, string> = Object.fromEntries(Object.values(PAGES).map((p) => [p.id, p.label])) as Record<View, string>;

type TabId = "dashboard" | "orders" | "products" | "customers" | "messages" | "analytics" | "automations";
const TABS: TabId[] = ["dashboard", "orders", "products", "customers", "messages", "analytics", "automations"];
const SUBS: Partial<Record<TabId, { id: View; label: string }[]>> = {
  customers: [{ id: "customers", label: "Clients" }, { id: "feedback", label: "Review Notes" }],
  messages: [{ id: "messages", label: "Inbox" }, { id: "email", label: "Briefings" }],
  automations: [{ id: "automations", label: "Workflows" }, { id: "integrations", label: "Integrations" }],
};
const GROUP_OF: Partial<Record<View, TabId>> = { feedback: "customers", email: "messages", integrations: "automations" };
const tabOf = (v: View): TabId | null => GROUP_OF[v] ?? (TABS.includes(v as TabId) ? (v as TabId) : null);
const TABS_NARROW = 4;

const PHONE_MORE: { id: string; label: string; items: { id: View; sub?: boolean; roles?: UserRole[] }[] }[] = [
  {
    id: "primary",
    label: "Practice Areas",
    items: [
      { id: "products", roles: ["manager"] },
      { id: "customers", roles: ["manager", "hr"] },
      { id: "feedback", sub: true, roles: ["manager", "hr"] },
      { id: "messages", roles: ["manager", "hr", "intern"] },
      { id: "email", sub: true, roles: ["manager", "hr"] },
      { id: "analytics", roles: ["manager"] },
      { id: "automations", roles: ["manager"] },
      { id: "integrations", sub: true, roles: ["manager"] },
    ],
  },
  { id: "tools", label: "Workspace and tools", items: [{ id: "workspace" }, { id: "philco-log", roles: ["manager"] }, { id: "settings" }, { id: "help" }] },
];

function MoreMenu({ items, view, onGo, onClose, triggerRef }: { items: TabId[]; view: View; onGo: (v: View) => void; onClose: () => void; triggerRef: RefObject<HTMLElement | null> }) {
  const ref = useRef<HTMLDivElement>(null);
  const current = tabOf(view);
  useEffect(() => {
    ref.current?.querySelector<HTMLElement>("button")?.focus();
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") { onClose(); triggerRef.current?.focus(); } };
    const onDown = (e: PointerEvent) => {
      const t = e.target as Node;
      if (!ref.current?.contains(t) && !triggerRef.current?.contains(t)) onClose();
    };
    window.addEventListener("keydown", onKey);
    window.addEventListener("pointerdown", onDown);
    return () => { window.removeEventListener("keydown", onKey); window.removeEventListener("pointerdown", onDown); };
  }, [onClose, triggerRef]);
  return (
    <motion.div
      ref={ref}
      id="cb-more-menu"
      className="cb-float absolute right-0 top-[calc(100%+10px)] z-50 w-[248px] rounded-[20px] p-1.5"
      initial={{ opacity: 0, y: -6, scale: 0.97 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      exit={{ opacity: 0, y: -4, scale: 0.98, transition: { duration: 0.14 } }}
      transition={{ duration: 0.3, ease: BACK }}
      style={{ transformOrigin: "top right" }}
    >
      <ul className="m-0 grid list-none gap-0.5 p-0">
        {items.map((id) => {
          const p = PAGES[id];
          const on = current === id;
          return (
            <li key={id}>
              <button
                type="button"
                aria-current={on ? "page" : undefined}
                onClick={() => { onGo(id); onClose(); }}
                className={`flex h-11 w-full items-center gap-3 rounded-[14px] px-3 text-left text-[14px] font-semibold transition-colors ${on ? "bg-[var(--cb-pill)] text-[var(--cb-on-pill)]" : "hover:bg-[var(--cb-well)]"}`}
              >
                <p.icon size={18} aria-hidden="true" className={on ? "" : "cb-muted"} />
                {p.label}
              </button>
            </li>
          );
        })}
      </ul>
    </motion.div>
  );
}

function MoreSheet({ view, role, onGo, onClose, triggerRef }: { view: View; role: UserRole; onGo: (v: View) => void; onClose: () => void; triggerRef: RefObject<HTMLButtonElement | null> }) {
  const ref = useRef<HTMLDivElement>(null);
  const close = useCallback(() => { onClose(); triggerRef.current?.focus(); }, [onClose, triggerRef]);
  useEffect(() => {
    (ref.current?.querySelector<HTMLElement>("[aria-current=page]") ?? ref.current?.querySelector<HTMLElement>("[data-sheet-item]"))?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") { e.preventDefault(); close(); return; }
      if (e.key !== "Tab" || !ref.current) return;
      const els = [...ref.current.querySelectorAll<HTMLElement>("button")];
      const first = els[0], last = els[els.length - 1];
      if (!first || !last) return;
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    };
    const mq = window.matchMedia("(min-width: 1024px)");
    const wide = () => { if (mq.matches) onClose(); };
    document.addEventListener("keydown", onKey);
    mq.addEventListener("change", wide);
    return () => { document.removeEventListener("keydown", onKey); mq.removeEventListener("change", wide); };
  }, [close, onClose]);
  return (
    <>
      <motion.button
        type="button"
        tabIndex={-1}
        aria-label="Close more pages"
        onClick={close}
        className="fixed inset-0 z-[44] cursor-default bg-[rgba(10,16,20,.32)] backdrop-blur-[2px] lg:hidden"
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
      />
      <motion.div
        ref={ref}
        id="cb-more-sheet"
        role="dialog"
        aria-modal="true"
        aria-label="More pages"
        className="cb-float cb-scroll fixed inset-x-3 bottom-[calc(max(12px,env(safe-area-inset-bottom))+68px)] z-[45] mx-auto max-h-[calc(100dvh-110px)] max-w-[380px] overflow-y-auto rounded-[24px] p-2 text-[var(--cb-text)] lg:hidden"
        initial={{ opacity: 0, y: 16, scale: 0.97 }}
        animate={{ opacity: 1, y: 0, scale: 1 }}
        exit={{ opacity: 0, y: 10, scale: 0.98, transition: { duration: 0.16 } }}
        transition={{ duration: 0.35, ease: BACK }}
        style={{ transformOrigin: "bottom center" }}
      >
        <div className="flex items-center justify-between px-2.5 pb-0.5 pt-1">
          <p className="text-[15px] font-bold">More</p>
          <button type="button" onClick={close} aria-label="Close" className="cb-muted grid h-9 w-9 place-items-center rounded-full hover:bg-[var(--cb-well)] hover:text-[var(--cb-text)]">
            <X size={18} aria-hidden="true" />
          </button>
        </div>
        {PHONE_MORE.map((g) => {
          const items = g.items.filter((x) => !x.roles || x.roles.includes(role));
          if (!items.length) return null;
          return (
          <nav key={g.id} aria-labelledby={`cb-more-${g.id}`} className="mt-0.5">
            <p id={`cb-more-${g.id}`} className="cb-faint px-3 pb-1 pt-2 text-[11px] font-semibold uppercase tracking-[0.06em]">{g.label}</p>
            <ul className="m-0 grid list-none gap-0.5 p-0">
              {items.map(({ id, sub }) => {
                const p = PAGES[id];
                const on = id === view;
                return (
                  <li key={id}>
                    <button
                      type="button"
                      data-sheet-item=""
                      aria-current={on ? "page" : undefined}
                      onClick={() => { onGo(id); close(); }}
                      className={`flex h-11 w-full items-center gap-3 rounded-[14px] pr-3 text-left text-[14.5px] font-semibold transition-colors ${sub ? "pl-9" : "pl-3"} ${on ? "bg-[var(--cb-pill)] text-[var(--cb-on-pill)]" : "hover:bg-[var(--cb-well)]"}`}
                    >
                      <p.icon size={sub ? 16 : 18} aria-hidden="true" className={on ? "" : "cb-muted"} />
                      {p.label}
                    </button>
                  </li>
                );
              })}
            </ul>
          </nav>
          );
        })}
      </motion.div>
    </>
  );
}

/* =========================================================================
   The shell
   ========================================================================= */

export default function CorbelDashboard({
  storeName: storeProp = "Philco",
  ownerName: ownerProp = "Mara Vance",
  ownerEmail = "manager@philco.co",
  role = "manager",
  onAskPhilco,
  palette: paletteProp = "mono",
  theme: themeProp = "light",
  onViewChange,
  initialView,
  requestedView,
  requestedOpenTask,
  advanceTaskRequest,
  onTasksChange,
  onAccountUpdate,
  className = "",
}: CorbelDashboardProps) {
  const reduce = useReducedMotion();
  const rootRef = useRef<HTMLDivElement>(null);
  const mainRef = useRef<HTMLElement>(null);
  const [theme, setTheme] = useState<CorbelTheme>(themeProp);
  useEffect(() => { setTheme(themeProp); }, [themeProp]);
  const [palette] = useState<CorbelPalette>(paletteProp);
  const [currency, setCurrency] = useState<BillingCurrency>("INR");
  const [ownerName, setOwnerName] = useState(ownerProp);
  useEffect(() => { setOwnerName(ownerProp); }, [ownerProp]);
  const [storeName, setStoreName] = useState(storeProp);
  useEffect(() => { setStoreName(storeProp); }, [storeProp]);
  const [view, setView] = useState<View>(() => {
    if (initialView && initialView in PAGES) {
      if (role !== "manager" && (initialView === "dashboard" || initialView === "philco-log" || initialView === "products" || initialView === "analytics" || initialView === "automations" || initialView === "integrations")) {
        return "orders";
      }
      if (role === "intern" && (initialView === "customers" || initialView === "feedback" || initialView === "email")) {
        return "orders";
      }
      return initialView as View;
    }
    return role === "manager" ? "dashboard" : "orders";
  });
  const prevRoleRef = useRef<UserRole>(role);
  useEffect(() => {
    if (prevRoleRef.current !== role) {
      prevRoleRef.current = role;
      setView(role === "manager" ? "dashboard" : "orders");
    }
  }, [role]);
  const onViewChangeRef = useRef(onViewChange);
  onViewChangeRef.current = onViewChange;
  useEffect(() => {
    onViewChangeRef.current?.(view);
  }, [view]);
  const [orders, setOrders] = useState<TaskRecord[]>([]);
  const [tasksLoading, setTasksLoading] = useState<boolean>(true);
  const [tasksError, setTasksError] = useState<string | null>(null);
  const [tasksTotal, setTasksTotal] = useState<number>(0);
  const [loadingMoreTasks, setLoadingMoreTasks] = useState<boolean>(false);

  const [workspace, setWorkspace] = useState<PhilcoWorkspaceData | null>(null);
  const [workspaceLoading, setWorkspaceLoading] = useState<boolean>(true);
  const [workspaceError, setWorkspaceError] = useState<string | null>(null);

  const [billingMonths, setBillingMonths] = useState<BillingSummaryMonth[]>([]);
  const [billingLoading, setBillingLoading] = useState<boolean>(false);
  const [billingError, setBillingError] = useState<string | null>(null);

  const loadTasks = useCallback(async () => {
    setTasksLoading(true);
    try {
      const page = await philcoApi.listTasksPage(role, { limit: 50, offset: 0 });
      setOrders(page.items.map(seedTaskRecord));
      setTasksTotal(page.total);
      setTasksError(null);
    } catch (err) {
      setTasksError(err instanceof Error ? err.message : "Could not load tasks.");
    } finally {
      setTasksLoading(false);
    }
  }, [role]);

  const loadMoreTasks = useCallback(async () => {
    if (loadingMoreTasks) return;
    setLoadingMoreTasks(true);
    try {
      const page = await philcoApi.listTasksPage(role, { limit: 50, offset: orders.length });
      setOrders((prev) => {
        const seen = new Set(prev.map((t) => t.id));
        const next = page.items.filter((t) => !seen.has(t.id)).map(seedTaskRecord);
        return [...prev, ...next];
      });
      setTasksTotal(page.total);
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not load more tasks.");
    } finally {
      setLoadingMoreTasks(false);
    }
  }, [loadingMoreTasks, orders.length, role]);

  const loadWorkspace = useCallback(async () => {
    setWorkspaceLoading(true);
    try {
      const data = await philcoApi.getWorkspaceData(role);
      setWorkspace(data);
      setWorkspaceError(null);
    } catch (err) {
      setWorkspaceError(err instanceof Error ? err.message : "Could not load workspace data.");
    } finally {
      setWorkspaceLoading(false);
    }
  }, [role]);

  useEffect(() => {
    void loadTasks();
    void loadWorkspace();
  }, [loadTasks, loadWorkspace]);

  useEffect(() => {
    if (!IS_API_MODE || role !== "manager") {
      setBillingMonths([]);
      setBillingLoading(false);
      setBillingError(null);
      return;
    }
    let active = true;
    setBillingLoading(true);
    void philcoApi
      .getBillingSummary()
      .then((res) => {
        if (!active) return;
        setBillingMonths(Array.isArray(res?.months) ? res.months : []);
        setBillingError(null);
      })
      .catch((err) => {
        if (!active) return;
        setBillingError(err instanceof Error ? err.message : "Could not load billing summary.");
      })
      .finally(() => {
        if (active) setBillingLoading(false);
      });
    return () => {
      active = false;
    };
  }, [role]);

  const onTasksChangeRef = useRef(onTasksChange);
  onTasksChangeRef.current = onTasksChange;
  useEffect(() => {
    onTasksChangeRef.current?.(orders);
  }, [orders]);
  const [openOrder, setOpenOrder] = useState<string | null>(null);
  const lastReqViewRef = useRef<number | null>(null);
  useEffect(() => {
    if (requestedView && requestedView.id !== lastReqViewRef.current) {
      lastReqViewRef.current = requestedView.id;
      if (requestedView.view in PAGES) {
        setView(requestedView.view as View);
        mainRef.current?.scrollTo({ top: 0 });
      }
    }
  }, [requestedView]);
  const lastOpenTaskRef = useRef<number | null>(null);
  useEffect(() => {
    if (requestedOpenTask && requestedOpenTask.tick !== lastOpenTaskRef.current) {
      lastOpenTaskRef.current = requestedOpenTask.tick;
      setOpenOrder(requestedOpenTask.id);
    }
  }, [requestedOpenTask]);
  const [bell, setBell] = useState(false);
  const [unread, setUnread] = useState<Set<string>>(() => new Set(["n1", "n2", "n3"]));
  const [toasts, setToasts] = useState<{ id: number; text: string }[]>([]);
  const [moreMenu, setMoreMenu] = useState(false);
  const [moreSheet, setMoreSheet] = useState(false);
  const tabsWrap = useRef<HTMLDivElement>(null);
  const moreTabRef = useRef<HTMLElement | null>(null);
  const sheetBtnRef = useRef<HTMLButtonElement | null>(null);
  const [containerW, setContainerW] = useState(1280);
  useEffect(() => {
    const el = rootRef.current;
    if (!el) return;
    const sync = () => {
      const next = el.clientWidth || el.getBoundingClientRect().width;
      if (next > 0) setContainerW(next);
    };
    sync();
    const ro = new ResizeObserver(sync);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const wideTabs = containerW >= 960;
  const narrowTabCount = containerW >= 780 ? TABS_NARROW : 3;
  const closeMenu = useCallback(() => setMoreMenu(false), []);
  const closeSheet = useCallback(() => setMoreSheet(false), []);
  useEffect(() => { if (wideTabs) setMoreMenu(false); }, [wideTabs]);

  const toast = useCallback((text: string) => {
    const id = Date.now() + Math.random();
    setToasts((t) => [...t.slice(-2), { id, text }]);
    window.setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 2800);
  }, []);

  const go = useCallback((v: View) => {
    setView(v);
    setBell(false);
    setMoreMenu(false);
    mainRef.current?.scrollTo({ top: 0 });
    if (typeof window !== "undefined" && window.matchMedia("(max-width: 1023.98px)").matches) {
      const top = rootRef.current?.getBoundingClientRect().top ?? 0;
      if (top < 0) window.scrollBy({ top, behavior: reduce ? "auto" : "smooth" });
    }
  }, [reduce]);

  const toggleTheme = (btn: HTMLElement | null) => setThemeTo(theme === "dark" ? "light" : "dark", btn);
  const setThemeTo = (next: CorbelTheme, btn?: HTMLElement | null) => {
    if (next === theme) return;
    const flip = () => { if (rootRef.current) rootRef.current.dataset.theme = next; setTheme(next); };
    const doc = document as Document & { startViewTransition?: (cb: () => void) => { ready: Promise<void> } };
    if (!doc.startViewTransition || reduce || !btn) { flip(); return; }
    const r = btn.getBoundingClientRect();
    const x = r.left + r.width / 2, y = r.top + r.height / 2;
    const end = Math.hypot(Math.max(x, window.innerWidth - x), Math.max(y, window.innerHeight - y));
    doc.startViewTransition(flip).ready.then(() => {
      document.documentElement.animate(
        { clipPath: [`circle(0px at ${x}px ${y}px)`, `circle(${end}px at ${x}px ${y}px)`] },
        { duration: 620, easing: "cubic-bezier(.65,0,.35,1)", pseudoElement: "::view-transition-new(root)" },
      );
    }).catch(() => { /* the wipe is decoration */ });
  };

  const ordersRef = useRef(orders);
  ordersRef.current = orders;

  const advance = useCallback(async (id: string) => {
    const target = ordersRef.current.find((o) => o.id === id);
    if (!target) {
      toast(`Task ${id} not found.`);
      return;
    }
    const next = FLOW[FLOW.indexOf(target.status) + 1];
    if (!next) return;
    try {
      const updated = await philcoApi.updateTaskStatus(id, next);
      const finalStatus = updated.status ?? next;
      const label = STATUS_LABEL[finalStatus].toLowerCase();
      setOrders((os) =>
        os.map((o) =>
          o.id === id
            ? {
                ...o,
                status: finalStatus,
                history: [...o.history, { status: finalStatus, ago: 0, by: ownerName }],
              }
            : o
        )
      );
      toast(`Task ${id} marked as ${label}`);
    } catch (err) {
      toast(err instanceof Error ? err.message : `Could not update task ${id}.`);
    }
  }, [ownerName, toast]);

  const lastAdvanceRef = useRef<number | null>(null);
  useEffect(() => {
    if (advanceTaskRequest && advanceTaskRequest.tick !== lastAdvanceRef.current) {
      lastAdvanceRef.current = advanceTaskRequest.tick;
      void advance(advanceTaskRequest.id);
    }
  }, [advanceTaskRequest, advance]);

  useEffect(() => {
    if (!bell) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setBell(false); };
    const onDown = (e: PointerEvent) => { if (!(e.target as HTMLElement).closest("[data-cb-bell]")) setBell(false); };
    window.addEventListener("keydown", onKey);
    window.addEventListener("pointerdown", onDown);
    return () => { window.removeEventListener("keydown", onKey); window.removeEventListener("pointerdown", onDown); };
  }, [bell]);

  const scopedOrders = useMemo(
    () => (IS_API_MODE ? orders : (getVisibleTasks(role, orders) as TaskRecord[])),
    [orders, role]
  );
  const openOrders = scopedOrders.filter(isOpenTask).length;
  const visibleNotices = useMemo(() => NOTICES.filter((n) => n.scopes.includes(role)), [role]);
  const unreadN = visibleNotices.filter((n) => unread.has(n.id)).length;

  const roleTabs: TabId[] = useMemo(() => {
    if (role === "manager") return TABS;
    if (role === "hr") return ["orders", "customers", "messages"];
    return ["orders", "messages"];
  }, [role]);

  const curTab = tabOf(view);
  const shownTabs = wideTabs || roleTabs.length <= narrowTabCount ? roleTabs : roleTabs.slice(0, narrowTabCount);
  const overTabs = wideTabs || roleTabs.length <= narrowTabCount ? [] : roleTabs.slice(narrowTabCount);
  const curInMore = curTab !== null && overTabs.includes(curTab);
  const tabValue: TabId | "more" | null = curInMore ? "more" : curTab;
  const tabItems: PillItem<TabId | "more">[] = [
    ...shownTabs.map((id) => ({ id, label: PAGES[id].label, count: id === "orders" ? openOrders : undefined })),
    ...(overTabs.length
      ? [{
          id: "more" as const,
          label: "More",
          current: false,
          trail: <ChevronDown size={14} strokeWidth={2.4} aria-hidden="true" className={`-ml-0.5 transition-transform ${moreMenu ? "rotate-180" : ""}`} />,
          sr: curInMore && curTab ? `, showing ${PAGES[curTab].label}` : undefined,
          attrs: { "aria-expanded": moreMenu, "aria-controls": moreMenu ? "cb-more-menu" : undefined },
        }]
      : []),
  ];
  const subs = curTab ? SUBS[curTab]?.filter((x) => role !== "intern" || x.id === "messages") : undefined;

  const inSheet = !TABS.includes(view as TabId) && view !== "dashboard";
  const dockBtns: { id: string; label: string; icon: LucideIcon; onClick: (el: HTMLButtonElement) => void; current?: boolean; expanded?: boolean; count?: number; bell?: boolean; className?: string }[] = [
    { id: "workspace", label: "Dockets", icon: Kanban, onClick: () => go("workspace"), current: view === "workspace", className: "max-lg:hidden" },
    ...(role === "manager" ? [{ id: "philco-log", label: "Philco Activity", icon: ShieldCheck, onClick: () => go("philco-log"), current: view === "philco-log", className: "max-lg:hidden" }] : []),
    { id: "settings", label: "Settings", icon: Settings, onClick: () => go("settings"), current: view === "settings", className: "max-lg:hidden" },
    { id: "help", label: "Handbook", icon: CircleHelp, onClick: () => go("help"), current: view === "help", className: "max-lg:hidden" },
    { id: "more", label: "More pages", icon: MoreHorizontal, onClick: () => { setBell(false); setMoreSheet((o) => !o); }, expanded: moreSheet, className: "lg:hidden" },
    { id: "bell", label: "Notifications", icon: Bell, onClick: () => setBell((b) => !b), expanded: bell, bell: true },
    { id: "theme", label: theme === "dark" ? "Switch to light theme" : "Switch to dark theme", icon: theme === "dark" ? Sun : Moon, onClick: (el) => toggleTheme(el) },
  ];

  return (
    <MotionConfig reducedMotion="user">
      <div
        ref={rootRef}
        data-theme={theme}
        data-palette={palette}
        className={`cb relative isolate flex w-full min-w-0 flex-col overflow-x-clip lg:h-[100dvh] lg:min-h-0 lg:overflow-hidden ${openOrder || moreSheet ? "z-[70]" : "z-10"} ${className}`}
      >
        <style>{STYLE}</style>
        {palette !== "mono" && (
          <div className="cb-mesh pointer-events-none fixed inset-0 -z-10 overflow-hidden lg:absolute" aria-hidden="true"><i /><i /><i /></div>
        )}

        <div className="relative mx-auto flex min-h-0 w-full max-w-[100rem] flex-1 flex-col lg:h-full">
          <div className="fixed inset-x-0 bottom-[max(12px,env(safe-area-inset-bottom))] z-40 flex justify-center lg:absolute lg:inset-x-auto lg:bottom-0 lg:left-5 lg:top-0 lg:items-center">
            <motion.nav
              aria-label="Workspace and tools"
              data-cb-bell=""
              className="relative flex gap-1 rounded-full bg-[var(--cb-dock)] p-1.5 text-[var(--cb-on-dock)] lg:flex-col lg:p-2 [.cb[data-theme=dark]_&]:shadow-[inset_0_0_0_1px_var(--cb-line)]"
              initial={{ opacity: 0, scale: 0.9 }}
              animate={{ opacity: 1, scale: 1 }}
              transition={{ duration: 0.7, ease: EXPO, delay: 0.1 }}
            >
              {role === "manager" && (
                <button type="button" onClick={() => go("dashboard")} aria-current={view === "dashboard" ? "page" : undefined} aria-label="Overview" className="cb-dock-btn lg:hidden"><Logo className="h-[18px] w-[18px]" /></button>
              )}
              <button type="button" onClick={() => go("orders")} aria-current={view === "orders" ? "page" : undefined} aria-label={`Task Table, ${openOrders} open`} className="cb-dock-btn lg:hidden">
                <Kanban size={18} aria-hidden="true" />
                <span className="absolute right-px top-0.5 h-[18px] min-w-[18px] rounded-full bg-[var(--cb-coral)] px-[5px] text-center text-[11px] font-bold leading-[18px] text-black">{openOrders}</span>
              </button>
              <span className="mx-1 my-2.5 w-px bg-white/15 lg:hidden" aria-hidden="true" />
              {dockBtns.map((b) => (
                <div key={b.id} className="contents">
                  {b.id === "bell" && <span className="mx-1 my-2.5 w-px bg-white/15 lg:mx-2.5 lg:my-1 lg:h-px lg:w-auto" aria-hidden="true" />}
                  <button
                    type="button"
                    ref={b.id === "more" ? sheetBtnRef : undefined}
                    onClick={(e) => b.onClick(e.currentTarget)}
                    aria-label={b.count ? `${b.label}, ${b.count} open cards` : b.id === "more" && inSheet ? `${b.label}, showing ${PAGES[view].label}` : b.label}
                    aria-current={b.current ? "page" : undefined}
                    aria-expanded={b.bell || b.id === "more" ? b.expanded : undefined}
                    aria-haspopup={b.bell || b.id === "more" ? "dialog" : undefined}
                    aria-controls={b.id === "more" && b.expanded ? "cb-more-sheet" : undefined}
                    data-on={b.id === "more" && inSheet ? "true" : undefined}
                    className={`cb-dock-btn ${b.className ?? ""}`}
                  >
                    <motion.span key={b.id === "theme" ? theme : b.id} className="inline-flex" initial={b.id === "theme" ? { opacity: 0, scale: 0.8 } : false} animate={{ opacity: 1, scale: 1 }} transition={{ duration: 0.45, ease: BACK }}>
                      <b.icon size={18} aria-hidden="true" />
                    </motion.span>
                    {b.count ? <span className="absolute right-px top-0.5 h-[18px] min-w-[18px] rounded-full bg-[var(--cb-coral)] px-[5px] text-center text-[11px] font-bold leading-[18px] text-black">{b.count}</span> : null}
                    {b.bell && unreadN > 0 && <span className="absolute right-[11px] top-[10px] h-2 w-2 rounded-full bg-[var(--cb-down)] shadow-[0_0_0_2px_var(--cb-dock)]" aria-hidden="true" />}
                    <span className="cb-tipr">{b.id === "theme" ? "Theme" : b.label}</span>
                  </button>
                </div>
              ))}

              <AnimatePresence>
                {bell && (
                  <div className="absolute bottom-[calc(100%+10px)] left-1/2 w-[min(360px,calc(100vw-24px))] -translate-x-1/2 lg:bottom-auto lg:left-[calc(100%+14px)] lg:top-1/2 lg:translate-x-0 lg:-translate-y-1/2">
                    <motion.div
                      role="dialog"
                      aria-label="Notifications"
                      className="cb-float overflow-hidden rounded-[22px] text-[var(--cb-text)]"
                      initial={{ opacity: 0, scale: 0.95, y: 8 }}
                      animate={{ opacity: 1, scale: 1, y: 0 }}
                      exit={{ opacity: 0, scale: 0.97, y: 4, transition: { duration: 0.15 } }}
                      transition={{ duration: 0.35, ease: BACK }}
                    >
                      <div className="flex items-center justify-between border-b border-[var(--cb-line)] px-4 py-3.5">
                        <b className="text-sm font-bold">Notifications</b>
                        <button type="button" className="text-[12.5px] font-semibold text-[var(--cb-primary-ink)] hover:underline" onClick={() => setUnread(new Set())}>Mark all read</button>
                      </div>
                      <ul className="m-0 list-none p-0">
                        {visibleNotices.map((n, i) => {
                          const on = unread.has(n.id);
                          return (
                            <motion.li key={n.id} className={`flex gap-[11px] border-b border-[var(--cb-line)] px-4 py-3 transition-colors last:border-b-0 ${on ? "bg-[color-mix(in_srgb,var(--cb-primary-soft)_55%,transparent)]" : ""}`} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.05 + i * 0.04, duration: 0.4 }}>
                              <span className="cb-well grid h-8 w-8 flex-none place-items-center rounded-full text-[var(--cb-primary)]"><n.icon size={16} aria-hidden="true" /></span>
                              <span className="min-w-0"><p className="text-[13.5px]">{n.text}</p><small className="cb-faint text-xs">{relTime(n.ago)}{on ? " · new" : ""}</small></span>
                            </motion.li>
                          );
                        })}
                      </ul>
                    </motion.div>
                  </div>
                )}
              </AnimatePresence>
            </motion.nav>
          </div>

          <motion.header
            className="hidden items-center justify-between gap-4 px-4 pb-3 pt-4 sm:px-6 lg:flex lg:pb-4 lg:pl-[104px] lg:pr-7 lg:pt-[18px]"
            initial={{ opacity: 0, y: -6 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.45, ease: EXPO }}
          >
            <div ref={tabsWrap} className="relative min-w-0 max-w-full">
              <PillTabs<TabId | "more">
                variant="ink"
                label="Primary"
                value={tabValue}
                onSelect={(v) => {
                  if (v !== "more") { go(v); return; }
                  moreTabRef.current = tabsWrap.current?.querySelector<HTMLElement>('[data-tab="more"]') ?? null;
                  setMoreMenu((o) => !o);
                }}
                items={tabItems}
              />
              <AnimatePresence>
                {moreMenu && overTabs.length > 0 && <MoreMenu items={overTabs} view={view} onGo={go} onClose={closeMenu} triggerRef={moreTabRef} />}
              </AnimatePresence>
            </div>
            {role === "manager" && (
              <div
                role="group"
                aria-label="Billing currency"
                className="inline-flex shrink-0 items-center rounded-lg bg-[var(--cb-glass-2)] p-0.5 shadow-[inset_0_0_0_1px_var(--cb-line-2)]"
              >
                {(["INR", "USD"] as const).map((c) => {
                  const on = currency === c;
                  return (
                    <button
                      key={c}
                      type="button"
                      onClick={() => { setCurrency(c); toast(`Billing currency switched to ${c === "INR" ? "Indian Rupee (₹)" : "US Dollar ($)"}`); }}
                      className={`whitespace-nowrap rounded-md px-2.5 py-1 text-[11.5px] font-semibold transition-colors ${on ? "bg-[var(--cb-pill)] text-[var(--cb-on-pill)]" : "cb-muted hover:text-[var(--cb-text)]"}`}
                    >
                      {c === "INR" ? "INR ₹" : "USD $"}
                    </button>
                  );
                })}
              </div>
            )}
          </motion.header>

          <main ref={mainRef} className="cb-scroll min-h-0 min-w-0 flex-1 px-4 pb-[120px] pt-4 sm:px-6 lg:overflow-y-auto lg:pb-12 lg:pl-[104px] lg:pr-7 lg:pt-0">
            <div className="mb-5 flex min-h-12 flex-wrap items-center gap-x-[clamp(20px,2.4vw,36px)] gap-y-3 max-md:mb-4">
              <RiseTitle key={view} text={TITLES[view]} />
              {subs && subs.length > 1 && (
                <motion.div key={`sub-${curTab}`} className="min-w-0 max-w-full max-md:order-3" initial={{ opacity: 0, x: -12 }} animate={{ opacity: 1, x: 0 }} transition={{ duration: 0.5, ease: EXPO }}>
                  <PillTabs<View>
                    variant="glass"
                    label="In this section"
                    value={view}
                    onSelect={go}
                    items={subs.map((x) => ({ id: x.id, label: x.label }))}
                  />
                </motion.div>
              )}
            </div>

            <AnimatePresence mode="wait" initial={false}>
              <motion.div key={view} exit={{ opacity: 0, y: -8, transition: { duration: 0.2 } }}>
                {view === "dashboard" && (
                  <DashboardView
                    storeName={storeName}
                    role={role}
                    currency={currency}
                    onGo={go}
                    onAskPhilco={onAskPhilco}
                    toast={toast}
                    tasksCount={tasksTotal || scopedOrders.length}
                    workspace={workspace}
                    billingMonths={billingMonths}
                    billingLoading={billingLoading}
                    billingError={billingError}
                  />
                )}
                {view === "orders" && (
                  <OrdersView
                    orders={orders}
                    role={role}
                    onOpen={setOpenOrder}
                    tasksLoading={tasksLoading}
                    tasksError={tasksError}
                    tasksTotal={tasksTotal}
                    loadingMoreTasks={loadingMoreTasks}
                    onLoadMore={loadMoreTasks}
                    onRetryTasks={loadTasks}
                  />
                )}
                {view === "products" && (
                  <MattersView
                    role={role}
                    currency={currency}
                    toast={toast}
                    onAskPhilco={onAskPhilco}
                    workspace={workspace}
                    workspaceLoading={workspaceLoading}
                    workspaceError={workspaceError}
                    onRetryWorkspace={loadWorkspace}
                  />
                )}
                {view === "customers" && (
                  <ClientsView
                    role={role}
                    currency={currency}
                    toast={toast}
                    onAskPhilco={onAskPhilco}
                    workspace={workspace}
                    workspaceLoading={workspaceLoading}
                    workspaceError={workspaceError}
                    onRetryWorkspace={loadWorkspace}
                  />
                )}
                {view === "feedback" && <ReviewNotesView role={role} currency={currency} toast={toast} onAskPhilco={onAskPhilco} />}
                {view === "messages" && (
                  <MessagesView
                    role={role}
                    currency={currency}
                    toast={toast}
                    onAskPhilco={onAskPhilco}
                    workspace={workspace}
                    workspaceLoading={workspaceLoading}
                    workspaceError={workspaceError}
                    onRetryWorkspace={loadWorkspace}
                  />
                )}
                {view === "email" && <BriefingsView role={role} currency={currency} toast={toast} onAskPhilco={onAskPhilco} />}
                {view === "analytics" && (
                  <UtilizationView
                    role={role}
                    currency={currency}
                    toast={toast}
                    onAskPhilco={onAskPhilco}
                    workspace={workspace}
                    workspaceLoading={workspaceLoading}
                    workspaceError={workspaceError}
                    onRetryWorkspace={loadWorkspace}
                  />
                )}
                {view === "automations" && <WorkflowsView role={role} currency={currency} toast={toast} onAskPhilco={onAskPhilco} />}
                {view === "integrations" && <IntegrationsView role={role} currency={currency} toast={toast} onAskPhilco={onAskPhilco} />}
                {view === "workspace" && (
                  <DocketsView
                    tasks={scopedOrders}
                    onOpenTask={setOpenOrder}
                    onAdvanceTask={advance}
                    onAskPhilco={onAskPhilco}
                  />
                )}
                {view === "help" && (
                  <HandbookView
                    role={role}
                    currency={currency}
                    toast={toast}
                    onAskPhilco={onAskPhilco}
                    workspace={workspace}
                    workspaceLoading={workspaceLoading}
                    workspaceError={workspaceError}
                    onRetryWorkspace={loadWorkspace}
                  />
                )}
                {view === "philco-log" && <PhilcoActivityView role={role} toast={toast} onAskPhilco={onAskPhilco} />}
                {view === "settings" && (
                  <SettingsView
                    owner={ownerName}
                    ownerEmail={ownerEmail}
                    role={role}
                    store={storeName}
                    currency={currency}
                    onCurrency={setCurrency}
                    onSave={({ name, store }) => { setOwnerName(name); setStoreName(store); }}
                    onAccountUpdate={onAccountUpdate}
                    toast={toast}
                  />
                )}
              </motion.div>
            </AnimatePresence>
          </main>
        </div>

        <AnimatePresence>
          {moreSheet && <MoreSheet view={view} role={role} onGo={go} onClose={closeSheet} triggerRef={sheetBtnRef} />}
        </AnimatePresence>

        <OrderSheet order={orders.find((o) => o.id === openOrder) ?? null} onClose={() => setOpenOrder(null)} onAdvance={advance} onAskPhilco={onAskPhilco} />

        <div className="pointer-events-none fixed inset-x-3 bottom-[92px] z-[90] grid justify-items-center gap-2 lg:bottom-[18px]" role="status" aria-live="polite">
          <AnimatePresence>
            {toasts.map((t) => (
              <motion.div
                key={t.id}
                layout
                className="pointer-events-auto flex max-w-[min(400px,calc(100vw-36px))] items-center gap-2.5 rounded-full bg-[var(--cb-pill)] py-2.5 pl-2.5 pr-4 text-[13.5px] font-semibold text-[var(--cb-on-pill)] shadow-[var(--cb-shadow-pop)]"
                initial={{ opacity: 0, y: 16, scale: 0.96 }}
                animate={{ opacity: 1, y: 0, scale: 1 }}
                exit={{ opacity: 0, y: 8, scale: 0.98, transition: { duration: 0.2 } }}
                transition={{ duration: 0.45, ease: BACK }}
              >
                <span className="grid h-[26px] w-[26px] flex-none place-items-center rounded-full bg-[var(--cb-mint)] text-[#14202a] shadow-[inset_0_0_0_1px_rgba(0,0,0,.08)]"><Check size={14} strokeWidth={2.4} aria-hidden="true" /></span>
                {t.text}
              </motion.div>
            ))}
          </AnimatePresence>
        </div>
      </div>
    </MotionConfig>
  );
}
