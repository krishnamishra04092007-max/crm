"use client";

import React from "react";
import { Database, Info, TrendingDown, TrendingUp } from "lucide-react";
import {
  Area,
  Bar,
  BarChart,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

export interface CopilotTable {
  query_id: string;
  title: string;
  columns: string[];
  rows: Record<string, unknown>[];
}

export interface MetricBlock {
  type: "metric";
  label: string;
  value: string;
  detail?: string | null;
  tone?: "up" | "down" | "neutral";
}

export interface LineChartPoint {
  x: string;
  y: number;
  forecast?: boolean;
  low?: number;
  high?: number;
}

export interface LineChartBlockData {
  type: "line_chart";
  title: string;
  x: string;
  series: { name: string; points: LineChartPoint[] }[];
  y_format?: "currency" | "number" | "percent";
}

export interface BarChartBlockData {
  type: "bar_chart";
  title: string;
  x: string;
  series: { name: string; points: { x: string; y: number }[] }[];
  y_format?: "currency" | "number" | "percent";
}

export interface TableBlockData {
  type: "table";
  columns: string[];
  rows: Record<string, unknown>[];
}

export interface NoticeBlockData {
  type: "notice";
  tone: "info" | "warn";
  text: string;
}

export type CopilotBlock =
  | MetricBlock
  | LineChartBlockData
  | BarChartBlockData
  | TableBlockData
  | NoticeBlockData
  | { type: string; [key: string]: unknown };

const SHORT_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function formatShortX(label: string): string {
  const m = /^(\d{4})-(\d{2})/.exec(label.trim());
  if (m) {
    const idx = Number(m[2]) - 1;
    if (idx >= 0 && idx < 12) return SHORT_MONTHS[idx];
  }
  return label.length > 10 ? `${label.slice(0, 9)}…` : label;
}

function formatYValue(val: number, fmt?: "currency" | "number" | "percent"): string {
  if (fmt === "currency") {
    return `$${val.toLocaleString("en-US", { maximumFractionDigits: 0 })}`;
  }
  if (fmt === "percent") {
    return `${val.toFixed(1)}%`;
  }
  return val.toLocaleString("en-US", { maximumFractionDigits: 2 });
}

function formatAxisTick(val: number, fmt?: "currency" | "number" | "percent"): string {
  const prefix = fmt === "currency" ? "$" : "";
  const suffix = fmt === "percent" ? "%" : "";
  const abs = Math.abs(val);
  if (abs >= 1_000_000) return `${prefix}${(val / 1_000_000).toFixed(1)}M${suffix}`;
  if (abs >= 1_000) return `${prefix}${(val / 1_000).toFixed(0)}K${suffix}`;
  return `${prefix}${val}${suffix}`;
}

export function formatCellValue(col: string, val: unknown): string {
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

export function CopilotTableCard({
  columns,
  rows,
  title,
}: {
  columns: string[];
  rows: Record<string, unknown>[];
  title: string;
}) {
  if (!rows.length) return null;
  return (
    <div className="bg-slate-50/80 border border-slate-200/80 rounded-xl overflow-hidden">
      <div className="px-3 py-2 border-b border-slate-200/70 flex items-center justify-between bg-white">
        <span className="text-[11px] font-bold text-slate-700 flex items-center gap-1.5">
          <Database className="w-3 h-3 text-amber-500" />
          {title}
        </span>
        <span className="text-[10px] font-mono text-slate-400">{rows.length} rows</span>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-[11px] text-left">
          <thead>
            <tr className="border-b border-slate-200/70 text-slate-400 bg-slate-50">
              {columns.slice(0, 4).map((col) => (
                <th key={col} className="py-1.5 px-2.5 font-medium whitespace-nowrap">
                  {col}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 bg-white">
            {rows.slice(0, 5).map((row, idx) => (
              <tr key={idx}>
                {columns.slice(0, 4).map((col) => (
                  <td key={col} className="py-1.5 px-2.5 text-slate-800 font-medium whitespace-nowrap">
                    {formatCellValue(col, row[col])}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function MetricCardRow({ metrics }: { metrics: MetricBlock[] }) {
  return (
    <div className="grid grid-cols-2 gap-2">
      {metrics.map((m, idx) => {
        const tone = m.tone || "neutral";
        return (
          <div
            key={`${m.label}-${idx}`}
            className="rounded-xl border border-slate-200/80 bg-slate-50/70 px-3 py-2"
          >
            <div className="flex items-center justify-between gap-1">
              <span className="text-[10px] font-medium text-slate-500 truncate">{m.label}</span>
              {tone === "up" && <TrendingUp className="w-3 h-3 text-emerald-600 shrink-0" />}
              {tone === "down" && <TrendingDown className="w-3 h-3 text-rose-600 shrink-0" />}
            </div>
            <div
              className={`text-xs font-bold mt-0.5 truncate ${
                tone === "up"
                  ? "text-emerald-700"
                  : tone === "down"
                  ? "text-rose-700"
                  : "text-slate-900"
              }`}
            >
              {m.value}
            </div>
            {m.detail && <div className="text-[10px] text-slate-400 truncate mt-0.5">{m.detail}</div>}
          </div>
        );
      })}
    </div>
  );
}

function LineChartBlock({ block }: { block: LineChartBlockData }) {
  const series = block.series?.[0];
  const points = series?.points || [];
  if (points.length < 3) return null;

  const hasForecast = points.some((p) => p.forecast);
  const hasRangeBand = points.some((p) => p.forecast && typeof p.low === "number" && typeof p.high === "number");
  let lastActualIdx = -1;
  points.forEach((p, idx) => {
    if (!p.forecast) lastActualIdx = idx;
  });

  const chartData = points.map((p, idx) => {
    const hasPointRange = typeof p.low === "number" && typeof p.high === "number";
    const isLastActual = idx === lastActualIdx;
    return {
      x: p.x,
      shortX: formatShortX(p.x),
      actual: !p.forecast ? p.y : null,
      forecast: p.forecast || isLastActual ? p.y : null,
      range:
        hasRangeBand && p.forecast && hasPointRange
          ? ([p.low, p.high] as [number, number])
          : hasRangeBand && isLastActual
          ? ([p.y, p.y] as [number, number])
          : null,
      isForecastPoint: Boolean(p.forecast),
      yVal: p.y,
      low: hasPointRange ? (p.low as number) : null,
      high: hasPointRange ? (p.high as number) : null,
    };
  });

  const ariaDesc = `${block.title} line chart across ${points.length} periods${
    hasForecast ? " including forecast" : ""
  }.`;

  return (
    <div
      className="rounded-xl border border-slate-200/80 bg-white p-3"
      role="img"
      aria-label={ariaDesc}
    >
      <div className="flex items-center justify-between gap-2 mb-2">
        <span className="text-[11px] font-bold text-slate-700 truncate">{block.title}</span>
        <div className="flex items-center gap-2.5 shrink-0 text-[10px] font-medium">
          <span className="text-slate-600 flex items-center gap-1">
            <span className="inline-block w-3 border-t-2 border-slate-900" />
            Actual
          </span>
          {hasForecast && (
            <span className="text-amber-600 flex items-center gap-1">
              <span className="inline-block w-3 border-t-2 border-dashed border-amber-400" />
              Forecast (estimate)
            </span>
          )}
        </div>
      </div>
      <div className="w-full h-[180px]">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={chartData} margin={{ top: 4, right: 8, left: 0, bottom: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#f1f5f9" />
            <XAxis dataKey="shortX" tick={{ fontSize: 10, fill: "#64748b" }} tickLine={false} axisLine={false} />
            <YAxis
              tick={{ fontSize: 10, fill: "#64748b" }}
              tickLine={false}
              axisLine={false}
              width={46}
              tickFormatter={(v) => formatAxisTick(Number(v), block.y_format)}
            />
            <Tooltip
              content={({ active, payload }) => {
                if (!active || !payload?.length) return null;
                const row = payload[0]?.payload as (typeof chartData)[number] | undefined;
                if (!row) return null;
                const valStr = formatYValue(row.yVal, block.y_format);
                const rangeStr =
                  row.isForecastPoint && row.low !== null && row.high !== null
                    ? ` · range ${formatYValue(row.low, block.y_format)} to ${formatYValue(row.high, block.y_format)}`
                    : "";
                return (
                  <div className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 shadow-sm text-[11px]">
                    <div className="font-semibold text-slate-800">{row.x}</div>
                    <div className={row.isForecastPoint ? "text-amber-700" : "text-slate-700"}>
                      {row.isForecastPoint ? `Forecast (est.): ${valStr}${rangeStr}` : `Actual: ${valStr}`}
                    </div>
                  </div>
                );
              }}
            />
            {hasRangeBand && (
              <Area
                type="monotone"
                dataKey="range"
                stroke="none"
                fill="#fef3c7"
                fillOpacity={0.7}
                connectNulls
              />
            )}
            <Line
              type="monotone"
              dataKey="actual"
              name={series?.name || "Actual"}
              stroke="#0f172a"
              strokeWidth={2}
              dot={{ r: 2.5, fill: "#0f172a" }}
              connectNulls={false}
            />
            {hasForecast && (
              <Line
                type="monotone"
                dataKey="forecast"
                name="Forecast (estimate)"
                stroke="#f59e0b"
                strokeWidth={2}
                strokeDasharray="4 4"
                dot={{ r: 3, fill: "#fbbf24" }}
                connectNulls
              />
            )}
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

function BarChartBlock({ block }: { block: BarChartBlockData }) {
  const series = block.series?.[0];
  const points = series?.points || [];
  if (points.length < 2) return null;

  const chartData = points.map((p) => ({
    x: p.x,
    shortX: formatShortX(p.x),
    y: p.y,
  }));

  const ariaDesc = `${block.title} bar chart showing ${points.length} categories.`;

  return (
    <div
      className="rounded-xl border border-slate-200/80 bg-white p-3"
      role="img"
      aria-label={ariaDesc}
    >
      <div className="text-[11px] font-bold text-slate-700 mb-2 truncate">{block.title}</div>
      <div className="w-full h-[180px]">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={chartData} margin={{ top: 4, right: 8, left: 0, bottom: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#f1f5f9" />
            <XAxis dataKey="shortX" tick={{ fontSize: 10, fill: "#64748b" }} tickLine={false} axisLine={false} />
            <YAxis
              tick={{ fontSize: 10, fill: "#64748b" }}
              tickLine={false}
              axisLine={false}
              width={46}
              tickFormatter={(v) => formatAxisTick(Number(v), block.y_format)}
            />
            <Tooltip
              contentStyle={{ fontSize: "11px", borderRadius: "8px", borderColor: "#e2e8f0" }}
              formatter={(value) => formatYValue(Number(value), block.y_format)}
              labelFormatter={(_, payload) => payload?.[0]?.payload?.x ?? ""}
            />
            <Bar dataKey="y" name={series?.name || "Value"} fill="#f59e0b" radius={[4, 4, 0, 0]} />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

function NoticeBanner({ block }: { block: NoticeBlockData }) {
  const isWarn = block.tone === "warn";
  return (
    <div
      className={`rounded-xl border px-3 py-2 text-[11px] flex items-center gap-2 ${
        isWarn
          ? "bg-amber-50/70 border-amber-200 text-amber-800"
          : "bg-slate-50/80 border-slate-200/80 text-slate-600"
      }`}
    >
      <Info className={`w-3.5 h-3.5 shrink-0 ${isWarn ? "text-amber-600" : "text-slate-400"}`} />
      <span>{block.text}</span>
    </div>
  );
}

type BlockRendererHandler = (block: CopilotBlock, idx: number, title?: string) => React.ReactNode;

const BLOCK_REGISTRY: Record<string, BlockRendererHandler> = {
  line_chart: (block, idx) => <LineChartBlock key={`lc-${idx}`} block={block as LineChartBlockData} />,
  bar_chart: (block, idx) => <BarChartBlock key={`bc-${idx}`} block={block as BarChartBlockData} />,
  notice: (block, idx) => <NoticeBanner key={`nt-${idx}`} block={block as NoticeBlockData} />,
  table: (block, idx, title) => {
    const tb = block as TableBlockData;
    return <CopilotTableCard key={`tb-${idx}`} columns={tb.columns} rows={tb.rows} title={title || "Results"} />;
  },
};

export function BlockRenderer({ blocks, title }: { blocks: CopilotBlock[]; title?: string }) {
  if (!blocks || blocks.length === 0) return null;

  const elements: React.ReactNode[] = [];
  let metricGroup: MetricBlock[] = [];

  const flushMetrics = (keyPrefix: number) => {
    if (metricGroup.length > 0) {
      elements.push(<MetricCardRow key={`mg-${keyPrefix}`} metrics={metricGroup} />);
      metricGroup = [];
    }
  };

  blocks.forEach((block, idx) => {
    if (!block || typeof block !== "object") return;
    if (block.type === "metric") {
      metricGroup.push(block as MetricBlock);
      return;
    }
    flushMetrics(idx);
    const handler = BLOCK_REGISTRY[block.type];
    if (handler) {
      elements.push(handler(block, idx, title));
    }
  });
  flushMetrics(blocks.length);

  return <div className="space-y-2.5">{elements}</div>;
}
