"use client";

import Link from "next/link";
import React, { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  Bookmark,
  DollarSign,
  FileText,
  Kanban,
  LayoutGrid,
  TrendingUp,
} from "lucide-react";
import type { Deal, Role } from "@/frontend/types";
import { formatCurrency, getDaysInStage } from "@/frontend/lib/format";
import { useRbac } from "@/frontend/providers/RbacProvider";

interface DashboardResponse {
  role: Role;
  kpis: {
    totalEcomRevenue: number;
    totalEcomOrders: number;
    collectionRate: number;
    totalPipelineValue: number;
    weightedForecast: number;
    wonRevenue: number;
    winRate: number;
    openDealsCount: number;
    rottingDealsCount: number;
    activeLeadsCount: number;
    openTasksCount: number;
  };
  monthlyTrend: Array<{
    ym: string;
    order_count: number;
    web_sales: number;
    mobile_sales: number;
    b2b_sales: number;
    total_sales: number;
  }>;
  categoryBreakdown: Array<{
    category: string;
    revenue: number;
    gross_profit: number | null;
    units: number;
    share_pct: number;
  }>;
  orderStatusRows: Array<{ order_status: string; cnt: number; amount: number }>;
  rottingDeals: Deal[];
}

export default function DashboardPage() {
  const { session } = useRbac();
  const [data, setData] = useState<DashboardResponse | null>(null);
  const [savedFlag, setSavedFlag] = useState(false);

  const loadDashboard = useCallback(async () => {
    try {
      const res = await fetch("/api/dashboard", { cache: "no-store" });
      if (res.ok) setData(await res.json());
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    let active = true;
    fetch("/api/dashboard", { cache: "no-store" })
      .then((r) => r.json())
      .then((d) => {
        if (active) setData(d);
      });
    return () => {
      active = false;
    };
  }, [session?.role]);

  if (!data) {
    return (
      <div className="space-y-4 animate-pulse">
        <div className="h-8 w-56 bg-slate-200 rounded-lg" />
        <div className="grid grid-cols-12 gap-4">
          <div className="col-span-8 h-80 bg-white rounded-2xl border border-slate-200" />
          <div className="col-span-4 h-80 bg-white rounded-2xl border border-slate-200" />
        </div>
      </div>
    );
  }

  const maxMonthly = Math.max(1, ...data.monthlyTrend.map((m) => m.total_sales));
  const totalAgingAmount = Math.max(
    1,
    data.orderStatusRows.reduce((s, r) => s + Number(r.amount || 0), 0)
  );
  const statusMap = new Map(data.orderStatusRows.map((r) => [r.order_status, r]));

  const agingBars = [
    { label: "Completed", key: "completed", color: "#10b981" },
    { label: "Shipped", key: "shipped", color: "#3b82f6" },
    { label: "Processing", key: "processing", color: "#f59e0b" },
    { label: "Refunded / Cancelled", key: "cancelled", color: "#ef4444" },
  ];

  // SVG chart coordinate math for stacked bars + trend line
  const chartW = 640;
  const chartH = 220;
  const padL = 44;
  const padR = 16;
  const padT = 16;
  const padB = 28;
  const plotW = chartW - padL - padR;
  const plotH = chartH - padT - padB;
  const count = Math.max(1, data.monthlyTrend.length);
  const slotW = plotW / count;
  const barW = Math.min(44, slotW * 0.62);

  const linePoints = data.monthlyTrend
    .map((m, idx) => {
      const cx = padL + idx * slotW + slotW / 2;
      const cy = padT + plotH - (m.total_sales / maxMonthly) * plotH;
      return `${cx},${cy}`;
    })
    .join(" ");

  const ringRadius = 38;
  const ringCirc = 2 * Math.PI * ringRadius;
  const ringOffset = ringCirc - (data.kpis.collectionRate / 100) * ringCirc;

  return (
    <div className="space-y-5 max-w-[1360px] mx-auto">
      {/* Context Strip matching uploaded screenshot */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="text-xs text-slate-500">
          Current:{" "}
          <span className="font-semibold text-slate-800">
            E-Commerce Revenue &amp; CRM Pipeline
          </span>{" "}
          · Active RBAC Role:{" "}
          <span className="font-bold uppercase text-amber-700">{session?.role ?? data.role}</span>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={() => {
              setSavedFlag(true);
              loadDashboard();
              setTimeout(() => setSavedFlag(false), 1800);
            }}
            className="inline-flex items-center gap-1.5 bg-white hover:bg-slate-50 border border-slate-200 rounded-xl px-3 py-1.5 text-xs font-semibold text-slate-700 shadow-2xs"
          >
            <Bookmark className="w-3.5 h-3.5 text-slate-500" />
            {savedFlag ? "Snapshot Saved" : "Save"}
          </button>
          <Link
            href="/orders"
            className="inline-flex items-center gap-1.5 bg-white hover:bg-slate-50 border border-slate-200 rounded-xl px-3 py-1.5 text-xs font-semibold text-slate-700 shadow-2xs"
          >
            <LayoutGrid className="w-3.5 h-3.5 text-slate-500" />
            Browse All
          </Link>
        </div>
      </div>

      {/* Main 12-col Analytics Row: Waterfall/Stacked Chart (8) + Category Breakdown (4) */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        {/* Left: Monthly E-Commerce Revenue Stacked Chart matching Cash Flow Waterfall */}
        <div className="xl:col-span-8 bg-white rounded-2xl border border-slate-200/80 p-5 shadow-2xs">
          <div className="flex flex-wrap items-start justify-between gap-2 mb-3">
            <div>
              <h2 className="text-sm font-bold text-slate-900">E-Commerce Revenue Waterfall</h2>
              <p className="text-xs text-slate-400">
                Monthly channel revenue — Web, Mobile App, B2B Portal ({data.monthlyTrend.length} months)
              </p>
            </div>
            <Link
              href="/deals"
              className="text-xs font-semibold text-amber-700 hover:text-amber-800 inline-flex items-center gap-1"
            >
              <Kanban className="w-3.5 h-3.5" /> Open Deals Kanban
            </Link>
          </div>

          <div className="flex items-baseline gap-2 mb-4">
            <span className="text-2xl font-bold text-slate-900 tracking-tight">
              {formatCurrency(data.kpis.totalEcomRevenue)}
            </span>
            <span className="text-xs text-slate-400">cumulative fulfilled sales</span>
          </div>

          {/* Crisp SVG Stacked Bar + Trend Line Chart */}
          <div className="w-full overflow-x-auto">
            <svg viewBox={`0 0 ${chartW} ${chartH}`} className="w-full h-56 min-w-[460px]">
              {/* Horizontal Gridlines */}
              {[0, 0.25, 0.5, 0.75, 1].map((t) => {
                const y = padT + plotH - t * plotH;
                const labelVal = Math.round((maxMonthly * t) / 1000);
                return (
                  <g key={t}>
                    <line
                      x1={padL}
                      y1={y}
                      x2={chartW - padR}
                      y2={y}
                      stroke="#e2e8f0"
                      strokeDasharray={t === 0 ? undefined : "3 3"}
                    />
                    <text x={padL - 8} y={y + 3} textAnchor="end" fontSize="9" fill="#94a3b8">
                      ${labelVal}k
                    </text>
                  </g>
                );
              })}

              {/* Stacked Bars */}
              {data.monthlyTrend.map((m, idx) => {
                const cx = padL + idx * slotW + slotW / 2;
                const x = cx - barW / 2;
                const hWeb = (m.web_sales / maxMonthly) * plotH;
                const hMob = (m.mobile_sales / maxMonthly) * plotH;
                const hB2b = (m.b2b_sales / maxMonthly) * plotH;

                const yWeb = padT + plotH - hWeb;
                const yMob = yWeb - hMob;
                const yB2b = yMob - hB2b;

                return (
                  <g key={m.ym}>
                    <rect x={x} y={yWeb} width={barW} height={hWeb} rx="2" fill="#22c55e" />
                    <rect x={x} y={yMob} width={barW} height={hMob} rx="2" fill="#ef4444" />
                    <rect x={x} y={yB2b} width={barW} height={hB2b} rx="2" fill="#f59e0b" />
                    <text
                      x={cx}
                      y={chartH - 8}
                      textAnchor="middle"
                      fontSize="9"
                      fill="#64748b"
                    >
                      {m.ym.slice(2)}
                    </text>
                  </g>
                );
              })}

              {/* Cumulative/Total Trend Line Overlay */}
              {data.monthlyTrend.length > 1 && (
                <polyline
                  fill="none"
                  stroke="#2563eb"
                  strokeWidth="2"
                  points={linePoints}
                />
              )}
              {data.monthlyTrend.map((m, idx) => {
                const cx = padL + idx * slotW + slotW / 2;
                const cy = padT + plotH - (m.total_sales / maxMonthly) * plotH;
                return (
                  <circle
                    key={`pt-${m.ym}`}
                    cx={cx}
                    cy={cy}
                    r="3.2"
                    fill="#ffffff"
                    stroke="#2563eb"
                    strokeWidth="2"
                  />
                );
              })}
            </svg>
          </div>

          <div className="mt-2 flex flex-wrap items-center gap-4 text-[11px] text-slate-600">
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-full bg-emerald-500" /> Web Storefront
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-full bg-red-500" /> Mobile App
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-full bg-amber-500" /> B2B Portal
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-0.5 w-3 bg-blue-600" /> Monthly Total Trend
            </span>
          </div>
        </div>

        {/* Right: Category Revenue Breakdown matching Expense Breakdown card */}
        <div className="xl:col-span-4 bg-white rounded-2xl border border-slate-200/80 p-5 shadow-2xs flex flex-col justify-between">
          <div>
            <h2 className="text-sm font-bold text-slate-900">Category Breakdown</h2>
            <p className="text-xs text-slate-400 mb-4">By product category, 2026 YTD</p>

            <div className="space-y-3">
              {data.categoryBreakdown.slice(0, 6).map((cat, idx) => (
                <div key={cat.category} className="space-y-1">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-medium text-slate-700 truncate pr-2">{cat.category}</span>
                    <div className="shrink-0 flex items-center gap-2">
                      <span className="font-semibold text-slate-900">
                        {formatCurrency(cat.revenue)}
                      </span>
                      <span className="text-[11px] text-slate-400 w-7 text-right">
                        {cat.share_pct}%
                      </span>
                    </div>
                  </div>
                  <div className="h-1.5 w-full bg-slate-100 rounded-full overflow-hidden">
                    <div
                      className="h-full rounded-full"
                      style={{
                        width: `${Math.max(6, cat.share_pct * 2.5)}%`,
                        backgroundColor: idx === 0 ? "#2563eb" : "#93c5fd",
                      }}
                    />
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="mt-4 pt-3 border-t border-slate-100 flex items-center justify-between text-xs">
            <span className="font-semibold text-slate-600">Total Fulfilled Orders</span>
            <span className="text-sm font-bold text-slate-900">
              {data.kpis.totalEcomOrders.toLocaleString()}
            </span>
          </div>
        </div>
      </div>

      {/* Bottom 3-Card Row matching Total Revenue / Accounts Receivable / AR Aging */}
      <div className="grid grid-cols-1 md:grid-cols-12 gap-4">
        {/* Card 1: Total E-Commerce Revenue */}
        <div className="md:col-span-3 bg-white rounded-2xl border border-slate-200/80 p-5 shadow-2xs flex flex-col justify-between">
          <div className="flex items-center justify-between">
            <div className="h-9 w-9 rounded-xl bg-amber-50 border border-amber-200/70 text-amber-600 flex items-center justify-center">
              <DollarSign className="w-4 h-4" />
            </div>
            <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700">
              ↗ 18.4%
            </span>
          </div>
          <div className="mt-5">
            <div className="text-xl font-bold text-slate-900">
              {formatCurrency(data.kpis.totalEcomRevenue)}
            </div>
            <div className="text-xs text-slate-400 mt-0.5">Total E-Commerce Revenue</div>
          </div>
        </div>

        {/* Card 2: Open CRM Pipeline */}
        <div className="md:col-span-3 bg-white rounded-2xl border border-slate-200/80 p-5 shadow-2xs flex flex-col justify-between">
          <div className="flex items-center justify-between">
            <div className="h-9 w-9 rounded-xl bg-amber-50 border border-amber-200/70 text-amber-600 flex items-center justify-center">
              <FileText className="w-4 h-4" />
            </div>
            <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700">
              <TrendingUp className="w-3 h-3 inline mr-0.5" />
              {data.kpis.winRate}% Win
            </span>
          </div>
          <div className="mt-5">
            <div className="text-xl font-bold text-slate-900">
              {formatCurrency(data.kpis.totalPipelineValue)}
            </div>
            <div className="text-xs text-slate-400 mt-0.5">
              Open B2B Pipeline ({data.kpis.openDealsCount} deals)
            </div>
          </div>
        </div>

        {/* Card 3: Order Fulfillment & Collection Aging Donut Gauge */}
        <div className="md:col-span-6 bg-white rounded-2xl border border-slate-200/80 p-5 shadow-2xs">
          <div className="flex items-start justify-between mb-3">
            <div>
              <h3 className="text-sm font-bold text-slate-900">Order Fulfillment &amp; Collection</h3>
              <p className="text-xs text-slate-400">Payment capture health &amp; order status distribution</p>
            </div>
            <div className="text-right">
              <div className="text-sm font-bold text-slate-900">
                {formatCurrency(data.kpis.wonRevenue)}
              </div>
              <div className="text-[11px] text-slate-400">CRM Won Deals</div>
            </div>
          </div>

          <div className="flex flex-col sm:flex-row items-center gap-6">
            {/* Donut Gauge matching 84% Collection Rate */}
            <div className="relative h-24 w-24 shrink-0 flex items-center justify-center">
              <svg viewBox="0 0 96 96" className="h-24 w-24 -rotate-90">
                <circle
                  cx="48"
                  cy="48"
                  r={ringRadius}
                  fill="none"
                  stroke="#f1f5f9"
                  strokeWidth="8"
                />
                <circle
                  cx="48"
                  cy="48"
                  r={ringRadius}
                  fill="none"
                  stroke="#f59e0b"
                  strokeWidth="8"
                  strokeLinecap="round"
                  strokeDasharray={ringCirc}
                  strokeDashoffset={ringOffset}
                />
              </svg>
              <div className="absolute inset-0 flex flex-col items-center justify-center">
                <span className="text-base font-bold text-amber-600">
                  {data.kpis.collectionRate}%
                </span>
                <span className="text-[9px] text-slate-400">Fulfilled</span>
              </div>
            </div>

            {/* Colored Horizontal Bars matching Current / 31-60 / 61-90 / 90+ */}
            <div className="flex-1 w-full space-y-2">
              {agingBars.map((bar) => {
                const row =
                  bar.key === "cancelled"
                    ? {
                        amount:
                          Number(statusMap.get("cancelled")?.amount || 0) +
                          Number(statusMap.get("refunded")?.amount || 0),
                      }
                    : statusMap.get(bar.key);
                const amt = Number(row?.amount || 0);
                const pct = Math.max(4, Math.round((amt / totalAgingAmount) * 100));
                return (
                  <div key={bar.label} className="space-y-0.5">
                    <div className="flex items-center justify-between text-[11px]">
                      <span className="text-slate-500">{bar.label}</span>
                      <span className="font-semibold text-slate-800">{formatCurrency(amt)}</span>
                    </div>
                    <div className="h-1.5 w-full bg-slate-100 rounded-full overflow-hidden">
                      <div
                        className="h-full rounded-full"
                        style={{ width: `${pct}%`, backgroundColor: bar.color }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      </div>

      {/* Compact Krayin Rotting Deals Alert Strip */}
      {data.rottingDeals.length > 0 && (
        <div className="bg-white rounded-2xl border border-amber-200/80 p-4 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <AlertTriangle className="w-4 h-4 text-amber-500 shrink-0" />
            <span className="text-xs font-semibold text-slate-800">
              {data.kpis.rottingDealsCount} Rotting CRM Deals need follow-up:
            </span>
            <div className="flex flex-wrap gap-2">
              {data.rottingDeals.map((d) => (
                <Link
                  key={d.id}
                  href={`/deals/${d.id}`}
                  className="text-xs px-2.5 py-1 rounded-lg bg-amber-50 hover:bg-amber-100 text-amber-800 font-medium border border-amber-200/70"
                >
                  {d.title} ({getDaysInStage(d.stage_entered_at)}d)
                </Link>
              ))}
            </div>
          </div>
          <Link href="/deals" className="text-xs font-semibold text-blue-600 hover:underline">
            Manage in Kanban →
          </Link>
        </div>
      )}
    </div>
  );
}
