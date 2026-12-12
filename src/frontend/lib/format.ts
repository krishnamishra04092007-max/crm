import type { Deal } from "../types";

export function formatCurrency(amount: number, currency = "USD"): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency,
    maximumFractionDigits: 0,
  }).format(Number(amount || 0));
}

export function formatCompactCurrency(amount: number): string {
  const num = Number(amount || 0);
  if (num >= 1_000_000) return `$${(num / 1_000_000).toFixed(1)}M`;
  if (num >= 1_000) return `$${(num / 1_000).toFixed(1)}k`;
  return `$${num.toFixed(0)}`;
}

export function getDaysInStage(stageEnteredAt: string): number {
  if (!stageEnteredAt) return 0;
  const iso = stageEnteredAt.includes("T")
    ? stageEnteredAt
    : stageEnteredAt.replace(" ", "T") + "Z";
  const parsed = Date.parse(iso);
  if (Number.isNaN(parsed)) return 0;
  return Math.max(0, Math.floor((Date.now() - parsed) / 86400000));
}

export function isDealRotting(deal: Deal): boolean {
  if (deal.stage_is_won || deal.stage_is_lost) return false;
  const threshold = deal.pipeline_rotting_days ?? 14;
  return getDaysInStage(deal.stage_entered_at) > threshold;
}

export function getInitials(name: string): string {
  const parts = (name || "U").trim().split(/\s+/);
  return parts
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() ?? "")
    .join("");
}

export function formatDateShort(dateStr: string | null | undefined): string {
  if (!dateStr) return "—";
  const parsed = new Date(dateStr.includes("T") ? dateStr : dateStr.replace(" ", "T"));
  if (Number.isNaN(parsed.getTime())) return dateStr;
  return parsed.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
}
