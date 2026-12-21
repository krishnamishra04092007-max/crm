"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import React, { useEffect, useRef, useState } from "react";
import {
  Bell,
  Building2,
  CalendarCheck2,
  ChevronDown,
  ChevronRight,
  FileSpreadsheet,
  Kanban,
  LayoutDashboard,
  LogOut,
  Menu,
  Package,
  PanelLeftClose,
  PanelLeftOpen,
  Search,
  Settings,
  ShieldCheck,
  Sparkles,
  UserPlus,
  Users,
  X,
} from "lucide-react";
import { ROLE_PROFILES } from "@/frontend/roles";
import type { Account, Contact, Deal, Lead, Role } from "@/frontend/types";
import { formatCurrency } from "../../lib/format";
import { CopilotPanel } from "../copilot/CopilotPanel";
import { useRbac } from "../../providers/RbacProvider";

interface NavSection {
  id: string;
  label: string;
  items: Array<{ href: string; label: string; icon: React.ComponentType<{ className?: string }> }>;
}

const NAV_SECTIONS: NavSection[] = [
  {
    id: "views",
    label: "CRM Pipeline",
    items: [
      { href: "/", label: "Overview", icon: LayoutDashboard },
      { href: "/deals", label: "Deals", icon: Kanban },
      { href: "/leads", label: "Leads", icon: UserPlus },
      { href: "/accounts", label: "Organizations", icon: Building2 },
      { href: "/contacts", label: "Contacts", icon: Users },
      { href: "/activities", label: "Tasks & Calls", icon: CalendarCheck2 },
    ],
  },
  {
    id: "commerce",
    label: "Commerce & ERP",
    items: [
      { href: "/orders", label: "Orders & SQL", icon: Package },
      { href: "/quotes", label: "Catalog & Quotes", icon: FileSpreadsheet },
    ],
  },
  {
    id: "security",
    label: "Governance",
    items: [
      { href: "/rbac", label: "RBAC & Audit", icon: ShieldCheck },
      { href: "/settings", label: "Settings", icon: Settings },
    ],
  },
];

const PAGE_META: Record<string, { title: string; subtitle: string }> = {
  "/": { title: "Overview", subtitle: "E-commerce revenue, CRM pipeline & live workspace insights" },
  "/deals": { title: "Deals", subtitle: "Kanban stage progression & forecast pipeline" },
  "/leads": { title: "Leads", subtitle: "Inbound scoring & 1-click conversion into Deals" },
  "/orders": { title: "Orders & SQL Explorer", subtitle: "RBAC-projected e-commerce inventory, orders & trends" },
  "/contacts": { title: "Contacts", subtitle: "Stakeholders & decision-makers (RBAC PII-masked)" },
  "/accounts": { title: "Organizations", subtitle: "Wholesale & enterprise B2B customer accounts" },
  "/activities": { title: "Tasks & Calls", subtitle: "Follow-ups, meetings, calls & timeline notes" },
  "/quotes": { title: "Catalog & Quotes", subtitle: "36-SKU product catalog & commercial deal quotes" },
  "/rbac": { title: "RBAC & Audit Logs", subtitle: "Policy matrix, role verification & immutable PEP log" },
  "/settings": { title: "Settings", subtitle: "Pipelines, rotting thresholds & custom attributes" },
};

export function CrmShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { session, allowDemoSwitch, quickSwitchRole, signOut, openSignInModal } = useRbac();

  const [copilotOpen, setCopilotOpen] = useState(true);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [openSections, setOpenSections] = useState<Record<string, boolean>>({
    views: true,
    commerce: true,
    security: true,
  });

  const [searchQuery, setSearchQuery] = useState("");
  const [searchOpen, setSearchOpen] = useState(false);
  const [roleMenuOpen, setRoleMenuOpen] = useState(false);
  const [results, setResults] = useState<{
    deals: Deal[];
    leads: Lead[];
    contacts: Contact[];
    accounts: Account[];
  }>({ deals: [], leads: [], contacts: [], accounts: [] });

  const searchRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const roleRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        inputRef.current?.focus();
        setSearchOpen(true);
      }
      if (e.key === "Escape") {
        setSearchOpen(false);
        setRoleMenuOpen(false);
        setMobileNavOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  useEffect(() => {
    const onClick = (e: MouseEvent) => {
      if (searchRef.current && !searchRef.current.contains(e.target as Node)) {
        setSearchOpen(false);
      }
      if (roleRef.current && !roleRef.current.contains(e.target as Node)) {
        setRoleMenuOpen(false);
      }
    };
    document.addEventListener("mousedown", onClick);
    return () => document.removeEventListener("mousedown", onClick);
  }, []);

  useEffect(() => {
    const q = searchQuery.trim();
    if (!q) return;
    const timer = setTimeout(async () => {
      try {
        const res = await fetch(`/api/search?q=${encodeURIComponent(q)}`);
        if (res.ok) setResults(await res.json());
      } catch {
        // ignore
      }
    }, 180);
    return () => clearTimeout(timer);
  }, [searchQuery]);

  const meta =
    PAGE_META[pathname] ??
    (pathname.startsWith("/deals/")
      ? { title: "Deal 360°", subtitle: "Activity timeline, properties & commercial quotes" }
      : { title: "CommerceCRM", subtitle: "Unified CRM, E-Commerce & Copilot RAG" });

  const roleProfile = session ? ROLE_PROFILES[session.role] : ROLE_PROFILES.intern;
  const totalResults =
    results.deals.length + results.leads.length + results.contacts.length + results.accounts.length;

  const toggleSection = (id: string) =>
    setOpenSections((prev) => ({ ...prev, [id]: !prev[id] }));

  const renderSidebarNav = (compact: boolean) => (
    <div className="flex flex-col flex-1 min-h-0 justify-between py-3 px-2.5">
      <div className="space-y-4 overflow-y-auto kanban-scroll pr-0.5">
        {NAV_SECTIONS.map((section) => {
          const isOpen = openSections[section.id] ?? true;
          return (
            <div key={section.id}>
              {!compact && (
                <button
                  type="button"
                  onClick={() => toggleSection(section.id)}
                  className="w-full flex items-center gap-1.5 px-2 py-1 text-[11px] font-medium uppercase tracking-wider text-[#93a59c] hover:text-white transition-colors"
                >
                  {isOpen ? (
                    <ChevronDown className="w-3 h-3 shrink-0" />
                  ) : (
                    <ChevronRight className="w-3 h-3 shrink-0" />
                  )}
                  <span className="truncate">{section.label}</span>
                </button>
              )}

              {(compact || isOpen) && (
                <nav className={`mt-1 flex flex-col gap-0.5 ${compact ? "items-center" : ""}`}>
                  {section.items.map((item) => {
                    const Icon = item.icon;
                    const active =
                      item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
                    return (
                      <Link
                        key={item.href}
                        href={item.href}
                        onClick={() => setMobileNavOpen(false)}
                        title={item.label}
                        className={`flex items-center gap-2.5 rounded-lg transition-colors text-[13px] ${
                          compact ? "h-9 w-9 justify-center" : "px-2.5 py-1.5"
                        } ${
                          active
                            ? "bg-white/12 text-white font-medium shadow-[inset_0_0_0_1px_rgba(255,255,255,0.12)]"
                            : "text-[#b6c5bd] hover:text-white hover:bg-white/[0.06]"
                        }`}
                      >
                        <Icon
                          className={`w-4 h-4 shrink-0 ${
                            active ? "text-emerald-400" : "text-[#93a59c]"
                          }`}
                        />
                        {!compact && <span className="truncate">{item.label}</span>}
                      </Link>
                    );
                  })}
                </nav>
              )}
            </div>
          );
        })}
      </div>

      {/* Bottom frappe/crm collapse & RBAC gateway trigger */}
      <div className="pt-3 mt-2 border-t border-white/10 space-y-1">
        <button
          type="button"
          onClick={openSignInModal}
          title="RBAC Role Gateway"
          className={`w-full flex items-center gap-2.5 rounded-lg text-xs text-[#b6c5bd] hover:text-white hover:bg-white/[0.06] transition-colors ${
            compact ? "h-9 justify-center px-0" : "px-2.5 py-1.5"
          }`}
        >
          <ShieldCheck className="w-4 h-4 text-emerald-400 shrink-0" />
          {!compact && <span className="truncate">Role Gateway ({roleProfile.avatar_initials})</span>}
        </button>

        <button
          type="button"
          onClick={() => setSidebarCollapsed((c) => !c)}
          title={compact ? "Expand sidebar" : "Collapse sidebar"}
          className={`hidden md:flex w-full items-center gap-2.5 rounded-lg text-xs text-[#93a59c] hover:text-white hover:bg-white/[0.06] transition-colors ${
            compact ? "h-9 justify-center px-0" : "px-2.5 py-1.5"
          }`}
        >
          {compact ? (
            <PanelLeftOpen className="w-4 h-4 shrink-0" />
          ) : (
            <>
              <PanelLeftClose className="w-4 h-4 shrink-0" />
              <span>Collapse</span>
            </>
          )}
        </button>
      </div>
    </div>
  );

  return (
    <div className="flex h-screen w-full overflow-hidden shell-rail-bg">
      {/* Desktop Obsidian-Forest Shell Rail (trycompai/crm + frappe/crm collapsible sections) */}
      <aside
        className={`hidden md:flex shrink-0 flex-col transition-all duration-200 z-20 ${
          sidebarCollapsed ? "w-[62px]" : "w-[228px]"
        }`}
      >
        <div
          className={`h-14 flex items-center shrink-0 border-b border-white/10 ${
            sidebarCollapsed ? "justify-center px-2" : "gap-2.5 px-4"
          }`}
        >
          <Link
            href="/"
            className="flex items-center gap-2.5 text-white hover:opacity-90 transition-opacity"
          >
            <span className="h-7 w-7 rounded-lg bg-emerald-500 text-slate-950 flex items-center justify-center font-bold shadow-xs shrink-0">
              <Sparkles className="w-4 h-4" />
            </span>
            {!sidebarCollapsed && (
              <span className="flex items-center gap-2">
                <span className="font-semibold text-sm tracking-tight text-white">Commerce</span>
                <span className="border-l border-white/20 pl-2 text-xs font-medium text-[#93a59c]">
                  CRM
                </span>
              </span>
            )}
          </Link>
        </div>

        {renderSidebarNav(sidebarCollapsed)}
      </aside>

      {/* Mobile Drawer */}
      {mobileNavOpen && (
        <div className="fixed inset-0 z-50 flex md:hidden bg-black/50">
          <div className="w-64 h-full shell-rail-bg flex flex-col border-r border-white/10">
            <div className="h-14 px-4 flex items-center justify-between border-b border-white/10">
              <span className="font-semibold text-sm text-white">Commerce CRM</span>
              <button
                type="button"
                onClick={() => setMobileNavOpen(false)}
                className="p-1 text-[#93a59c] hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            {renderSidebarNav(false)}
          </div>
          <div className="flex-1" onClick={() => setMobileNavOpen(false)} />
        </div>
      )}

      {/* Inset Crisp White Application Sheet (trycompai/crm shell-sheet-cut style) */}
      <div className="flex-1 flex min-w-0 bg-[#f8fafc] md:shell-sheet-cut overflow-hidden">
        <div className="flex-1 flex flex-col min-w-0 overflow-hidden">
          {/* Top Header Bar: Left Breadcrumb Title | Center Search Pill | Right Ask AI & Role Menu */}
          <header className="h-14 bg-white border-b border-slate-200/80 px-4 md:px-6 flex items-center justify-between gap-3 shrink-0 z-10">
            <div className="flex items-center gap-2.5 min-w-0">
              <button
                type="button"
                onClick={() => setMobileNavOpen(true)}
                className="p-1.5 rounded-lg text-slate-600 hover:bg-slate-100 md:hidden"
                aria-label="Open navigation"
              >
                <Menu className="w-4 h-4" />
              </button>
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  <h1 className="text-sm font-semibold text-slate-900 truncate">{meta.title}</h1>
                  <span className="hidden lg:inline text-xs text-slate-400 truncate">
                    — {meta.subtitle}
                  </span>
                </div>
              </div>
            </div>

            {/* Centered Command Search matching trycompai/crm AppShellSearch */}
            <div ref={searchRef} className="relative w-48 sm:w-72 md:w-80">
              <div className="flex items-center gap-2 bg-slate-50 hover:bg-slate-100/70 border border-slate-200/80 rounded-lg px-2.5 py-1.5 focus-within:bg-white focus-within:border-emerald-500 focus-within:ring-2 focus-within:ring-emerald-500/15 transition-all">
                <Search className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                <input
                  ref={inputRef}
                  value={searchQuery}
                  onFocus={() => setSearchOpen(true)}
                  onChange={(e) => {
                    const val = e.target.value;
                    setSearchQuery(val);
                    if (!val.trim()) setResults({ deals: [], leads: [], contacts: [], accounts: [] });
                    setSearchOpen(true);
                  }}
                  placeholder="Search companies, contacts, deals…"
                  className="w-full bg-transparent text-xs text-slate-800 placeholder:text-slate-400 focus:outline-none"
                />
                {searchQuery ? (
                  <button
                    type="button"
                    onClick={() => setSearchQuery("")}
                    className="text-slate-400 hover:text-slate-600"
                  >
                    <X className="w-3 h-3" />
                  </button>
                ) : (
                  <kbd className="hidden sm:inline-flex items-center text-[10px] font-mono text-slate-400 bg-white border border-slate-200 rounded px-1 py-0.2">
                    ⌘K
                  </kbd>
                )}
              </div>

              {searchOpen && searchQuery.trim().length > 0 && (
                <div className="absolute left-0 right-0 mt-1.5 bg-white border border-slate-200 rounded-xl shadow-xl overflow-hidden z-50 max-h-[380px] overflow-y-auto">
                  {totalResults === 0 ? (
                    <div className="p-4 text-xs text-slate-500 text-center">No matching CRM records</div>
                  ) : (
                    <div className="divide-y divide-slate-100">
                      {results.deals.length > 0 && (
                        <div className="p-2">
                          <div className="px-2 py-1 text-[10px] font-semibold uppercase text-slate-400">
                            Deals
                          </div>
                          {results.deals.map((d) => (
                            <button
                              key={`d-${d.id}`}
                              onClick={() => {
                                setSearchOpen(false);
                                router.push(`/deals/${d.id}`);
                              }}
                              className="w-full flex items-center justify-between px-2 py-1.5 rounded-lg hover:bg-slate-50 text-left text-xs"
                            >
                              <span className="font-medium text-slate-800 truncate">{d.title}</span>
                              <span className="font-semibold text-slate-600 ml-2 tabular-nums">
                                {formatCurrency(d.value)}
                              </span>
                            </button>
                          ))}
                        </div>
                      )}
                      {results.leads.length > 0 && (
                        <div className="p-2">
                          <div className="px-2 py-1 text-[10px] font-semibold uppercase text-slate-400">
                            Leads
                          </div>
                          {results.leads.map((l) => (
                            <button
                              key={`l-${l.id}`}
                              onClick={() => {
                                setSearchOpen(false);
                                router.push("/leads");
                              }}
                              className="w-full flex items-center justify-between px-2 py-1.5 rounded-lg hover:bg-slate-50 text-left text-xs"
                            >
                              <span className="font-medium text-slate-800 truncate">{l.title}</span>
                              <span className="text-[10px] text-emerald-700 font-semibold">{l.status}</span>
                            </button>
                          ))}
                        </div>
                      )}
                      {results.contacts.length > 0 && (
                        <div className="p-2">
                          <div className="px-2 py-1 text-[10px] font-semibold uppercase text-slate-400">
                            Contacts
                          </div>
                          {results.contacts.map((c) => (
                            <button
                              key={`c-${c.id}`}
                              onClick={() => {
                                setSearchOpen(false);
                                router.push("/contacts");
                              }}
                              className="w-full px-2 py-1.5 rounded-lg hover:bg-slate-50 text-left text-xs"
                            >
                              <div className="font-medium text-slate-800">
                                {c.first_name} {c.last_name}
                              </div>
                              <div className="text-[11px] text-slate-400">{c.email}</div>
                            </button>
                          ))}
                        </div>
                      )}
                      {results.accounts.length > 0 && (
                        <div className="p-2">
                          <div className="px-2 py-1 text-[10px] font-semibold uppercase text-slate-400">
                            Organizations
                          </div>
                          {results.accounts.map((a) => (
                            <button
                              key={`a-${a.id}`}
                              onClick={() => {
                                setSearchOpen(false);
                                router.push("/accounts");
                              }}
                              className="w-full px-2 py-1.5 rounded-lg hover:bg-slate-50 text-left text-xs"
                            >
                              <div className="font-medium text-slate-800">{a.name}</div>
                              <div className="text-[11px] text-slate-400">{a.industry}</div>
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )}
            </div>

            {/* Right Controls: Ask AI Presence Button + Notifications/Audit + Role Avatar Menu */}
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setCopilotOpen((v) => !v)}
                className={`inline-flex items-center gap-1.5 text-xs font-medium px-2.5 py-1.5 rounded-lg border transition-colors ${
                  copilotOpen
                    ? "bg-emerald-50 border-emerald-200 text-emerald-800"
                    : "bg-white hover:bg-slate-50 border-slate-200 text-slate-700"
                }`}
              >
                <span className="h-2 w-2 rounded-full bg-emerald-500" />
                <span className="hidden sm:inline">Ask AI</span>
              </button>

              <Link
                href="/rbac"
                title="RBAC Policy & Audit Logs"
                className="h-8 w-8 rounded-lg bg-white border border-slate-200 flex items-center justify-center text-slate-500 hover:text-slate-900 hover:bg-slate-50 transition-colors"
              >
                <Bell className="w-3.5 h-3.5" />
              </Link>

              <div ref={roleRef} className="relative">
                <button
                  type="button"
                  onClick={() => setRoleMenuOpen((v) => !v)}
                  className="h-8 px-2.5 rounded-lg bg-[#0c1712] hover:bg-emerald-900 text-white text-xs font-medium flex items-center gap-1.5 transition-colors"
                >
                  <span className="h-4 w-4 rounded-full bg-emerald-400 text-slate-950 text-[10px] font-bold flex items-center justify-center">
                    {roleProfile.avatar_initials}
                  </span>
                  <span className="hidden sm:inline capitalize text-xs">
                    {session?.role ?? "Guest"}
                  </span>
                </button>

                {roleMenuOpen && (
                  <div className="absolute right-0 mt-2 w-60 bg-white border border-slate-200 rounded-xl shadow-xl p-2 z-50 space-y-1">
                    <div className="px-2.5 py-1.5 border-b border-slate-100">
                      <div className="text-xs font-semibold text-slate-900 capitalize">
                        Role: {session?.role ?? "Signed Out"}
                      </div>
                      <div className="text-[11px] text-slate-400 truncate">
                        {session?.operator_id || "No active session"}
                      </div>
                    </div>
                    {allowDemoSwitch && (
                      <>
                        <div className="px-2 pt-1 text-[10px] font-semibold uppercase text-slate-400">
                          Quick Switch Role
                        </div>
                        {(["intern", "analyst", "manager"] as Role[]).map((r) => (
                          <button
                            key={r}
                            onClick={() => {
                              setRoleMenuOpen(false);
                              quickSwitchRole(r);
                            }}
                            className={`w-full text-left px-2.5 py-1.5 rounded-lg text-xs font-medium capitalize flex items-center justify-between ${
                              session?.role === r
                                ? "bg-emerald-50 text-emerald-800"
                                : "text-slate-700 hover:bg-slate-50"
                            }`}
                          >
                            <span>{r}</span>
                            {session?.role === r && <span className="text-[10px] font-semibold">Active</span>}
                          </button>
                        ))}
                      </>
                    )}
                    <div className={`${allowDemoSwitch ? "border-t border-slate-100 pt-1 mt-1 " : ""}space-y-1`}>
                      <button
                        onClick={() => {
                          setRoleMenuOpen(false);
                          openSignInModal();
                        }}
                        className="w-full text-left px-2.5 py-1.5 rounded-lg text-xs text-slate-600 hover:bg-slate-50"
                      >
                        Open CAPTCHA Sign-In
                      </button>
                      <button
                        onClick={() => {
                          setRoleMenuOpen(false);
                          signOut();
                        }}
                        className="w-full text-left px-2.5 py-1.5 rounded-lg text-xs text-rose-600 hover:bg-rose-50 flex items-center gap-1.5"
                      >
                        <LogOut className="w-3.5 h-3.5" /> Sign Out
                      </button>
                    </div>
                  </div>
                )}
              </div>
            </div>
          </header>

          {/* Main Workspace Scroll Area */}
          <main className="flex-1 overflow-y-auto px-4 md:px-6 pb-6 pt-4">{children}</main>
        </div>

        {/* Right Docked AI Copilot Drawer */}
        {copilotOpen && <CopilotPanel key={session?.role ?? "guest"} onClose={() => setCopilotOpen(false)} />}
      </div>
    </div>
  );
}
