"use client";

import React from "react";
import { Kanban, List, Plus, RefreshCw, Search } from "lucide-react";

export interface QuickFilterOption {
  key: string;
  label: string;
  count?: number;
}

interface ViewControlsBarProps {
  title: string;
  subtitle?: string;
  viewMode?: "kanban" | "list";
  onViewModeChange?: (mode: "kanban" | "list") => void;
  search?: string;
  onSearchChange?: (val: string) => void;
  searchPlaceholder?: string;
  quickFilters?: QuickFilterOption[];
  activeFilter?: string;
  onFilterChange?: (key: string) => void;
  onRefresh?: () => void;
  refreshing?: boolean;
  primaryActionLabel?: string;
  onPrimaryAction?: () => void;
  extraRight?: React.ReactNode;
}

/**
 * Unified list/kanban toolbar inspired by frappe/crm ViewControls.vue & trycompai/crm headers.
 */
export function ViewControlsBar({
  title,
  subtitle,
  viewMode,
  onViewModeChange,
  search,
  onSearchChange,
  searchPlaceholder = "Filter records...",
  quickFilters,
  activeFilter,
  onFilterChange,
  onRefresh,
  refreshing,
  primaryActionLabel,
  onPrimaryAction,
  extraRight,
}: ViewControlsBarProps) {
  return (
    <div className="bg-white border border-slate-200/80 rounded-2xl px-4 py-3 shadow-2xs space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
            <span>{title}</span>
            {subtitle && (
              <>
                <span className="text-slate-300">/</span>
                <span className="text-xs font-normal text-slate-500 truncate">{subtitle}</span>
              </>
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {onSearchChange && (
            <div className="flex items-center gap-1.5 bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5 w-48 focus-within:bg-white focus-within:border-emerald-500 transition-colors">
              <Search className="w-3.5 h-3.5 text-slate-400 shrink-0" />
              <input
                value={search ?? ""}
                onChange={(e) => onSearchChange(e.target.value)}
                placeholder={searchPlaceholder}
                className="w-full bg-transparent text-xs text-slate-800 placeholder:text-slate-400 focus:outline-none"
              />
            </div>
          )}

          {viewMode && onViewModeChange && (
            <div className="inline-flex items-center rounded-lg bg-slate-100 p-0.5 border border-slate-200/70">
              <button
                type="button"
                onClick={() => onViewModeChange("kanban")}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-medium transition-colors ${
                  viewMode === "kanban"
                    ? "bg-white text-slate-900 shadow-2xs"
                    : "text-slate-500 hover:text-slate-800"
                }`}
              >
                <Kanban className="w-3.5 h-3.5" />
                Kanban
              </button>
              <button
                type="button"
                onClick={() => onViewModeChange("list")}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-medium transition-colors ${
                  viewMode === "list"
                    ? "bg-white text-slate-900 shadow-2xs"
                    : "text-slate-500 hover:text-slate-800"
                }`}
              >
                <List className="w-3.5 h-3.5" />
                List
              </button>
            </div>
          )}

          {extraRight}

          {onRefresh && (
            <button
              type="button"
              onClick={onRefresh}
              title="Refresh"
              className="p-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-slate-600 transition-colors"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? "animate-spin" : ""}`} />
            </button>
          )}

          {primaryActionLabel && onPrimaryAction && (
            <button
              type="button"
              onClick={onPrimaryAction}
              className="inline-flex items-center gap-1.5 rounded-lg bg-[#0c1712] hover:bg-emerald-800 text-white px-3 py-1.5 text-xs font-semibold transition-colors shadow-xs"
            >
              <Plus className="w-3.5 h-3.5" />
              {primaryActionLabel}
            </button>
          )}
        </div>
      </div>

      {quickFilters && quickFilters.length > 0 && onFilterChange && (
        <div className="flex items-center gap-1.5 overflow-x-auto pt-1 border-t border-slate-100">
          {quickFilters.map((qf) => {
            const active = activeFilter === qf.key;
            return (
              <button
                key={qf.key}
                type="button"
                onClick={() => onFilterChange(qf.key)}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-[11px] font-medium whitespace-nowrap transition-colors ${
                  active
                    ? "bg-emerald-50 text-emerald-800 border border-emerald-200"
                    : "text-slate-500 hover:bg-slate-100 hover:text-slate-800 border border-transparent"
                }`}
              >
                <span>{qf.label}</span>
                {typeof qf.count === "number" && (
                  <span
                    className={`px-1.5 py-0.2 rounded text-[10px] tabular-nums ${
                      active ? "bg-emerald-100 text-emerald-900" : "bg-slate-100 text-slate-500"
                    }`}
                  >
                    {qf.count}
                  </span>
                )}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
