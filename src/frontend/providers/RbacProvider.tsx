"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { Check, Lock, RefreshCw, ShieldAlert, ShieldCheck, Sparkles, UserCheck } from "lucide-react";
import { ROLE_PROFILES } from "@/frontend/roles";
import type { Role, SessionUser } from "@/frontend/types";

interface RbacContextValue {
  session: SessionUser | null;
  loading: boolean;
  allowDemoSwitch: boolean;
  quickSwitchRole: (role: Role) => Promise<void>;
  signOut: () => Promise<void>;
  openSignInModal: () => void;
}

const RbacContext = createContext<RbacContextValue | null>(null);

export function useRbac() {
  const ctx = useContext(RbacContext);
  if (!ctx) throw new Error("useRbac must be used inside RbacProvider");
  return ctx;
}

export function RbacProvider({ children }: { children: React.ReactNode }) {
  const [session, setSession] = useState<SessionUser | null>(null);
  const [loading, setLoading] = useState(true);
  const [allowDemoSwitch, setAllowDemoSwitch] = useState(false);
  const [showGateway, setShowGateway] = useState(false);

  // Sign-in form state
  const [selectedRole, setSelectedRole] = useState<Role>("manager");
  const [operatorId, setOperatorId] = useState(ROLE_PROFILES.manager.display_id);
  const [pin, setPin] = useState("");
  const [captchaSvg, setCaptchaSvg] = useState("");
  const [captchaToken, setCaptchaToken] = useState("");
  const [captchaInput, setCaptchaInput] = useState("");
  const [authError, setAuthError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const loadCaptcha = useCallback(async () => {
    try {
      const res = await fetch("/api/auth/captcha", { cache: "no-store" });
      if (res.ok) {
        const data = await res.json();
        setCaptchaSvg(data.captcha_svg || "");
        setCaptchaToken(data.captcha_token || "");
        setCaptchaInput("");
      }
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    let active = true;
    fetch("/api/auth/session", { cache: "no-store" })
      .then(async (res) => {
        if (!active) return;
        let data: { authenticated?: boolean; session?: SessionUser; allow_demo_switch?: boolean } = {};
        try {
          data = await res.json();
        } catch {
          data = {};
        }
        setAllowDemoSwitch(Boolean(data.allow_demo_switch));
        if (res.ok && data.session) {
          setSession(data.session);
          setShowGateway(false);
        } else {
          setSession(null);
          setShowGateway(true);
          loadCaptcha();
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [loadCaptcha]);

  const selectRoleCard = (role: Role) => {
    setSelectedRole(role);
    setOperatorId(ROLE_PROFILES[role].display_id);
    setPin("");
    setAuthError("");
  };

  const handleSignIn = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setAuthError("");
    try {
      const res = await fetch("/api/auth/verify", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          role: selectedRole,
          operator_id: operatorId,
          pin,
          captcha_input: captchaInput,
          captcha_token: captchaToken,
          quick_switch: false,
        }),
      });
      const data = await res.json();
      if (!res.ok || !data.verified) {
        setAuthError(data.reason || "Verification failed");
        await loadCaptcha();
        return;
      }
      setSession({
        role: data.role,
        operator_id: data.operator_id,
        expires_at: data.expires_at,
        allowed_doc_types: data.allowed_doc_types,
        allowed_schema_relations: data.allowed_relations,
      });
      setPin("");
      setShowGateway(false);
    } finally {
      setSubmitting(false);
    }
  };

  const quickSwitchRole = async (role: Role) => {
    if (!allowDemoSwitch) {
      setShowGateway(true);
      loadCaptcha();
      return;
    }
    setSubmitting(true);
    setAuthError("");
    try {
      const res = await fetch("/api/auth/verify", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ role, quick_switch: true }),
      });
      const data = await res.json();
      if (res.ok && data.verified) {
        setSession({
          role: data.role,
          operator_id: data.operator_id,
          expires_at: data.expires_at,
          allowed_doc_types: data.allowed_doc_types,
          allowed_schema_relations: data.allowed_relations,
        });
        setShowGateway(false);
      } else {
        setAuthError(data.reason || "Quick role switch is disabled.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  const signOut = async () => {
    await fetch("/api/auth/verify", { method: "DELETE" });
    setSession(null);
    setPin("");
    setShowGateway(true);
    await loadCaptcha();
  };

  const openSignInModal = () => {
    setShowGateway(true);
    loadCaptcha();
  };

  if (loading) {
    return (
      <div className="h-screen w-full flex items-center justify-center bg-[#f7f8fa] text-sm text-slate-500">
        Verifying RBAC gateway session...
      </div>
    );
  }

  return (
    <RbacContext.Provider value={{ session, loading, allowDemoSwitch, quickSwitchRole, signOut, openSignInModal }}>
      {session && (
        <div key={session.role} className="contents">
          {children}
        </div>
      )}

      {showGateway && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-xs flex items-center justify-center p-4 overflow-y-auto">
          <div className="bg-white border border-slate-200 rounded-2xl shadow-2xl w-full max-w-4xl overflow-hidden my-auto">
            {/* Top Bar */}
            <div className="px-6 py-4 bg-slate-50 border-b border-slate-200 flex items-center justify-between">
              <div className="flex items-center gap-3">
                <div className="h-10 w-10 rounded-xl bg-amber-400 text-slate-900 flex items-center justify-center font-bold shadow-xs">
                  <Sparkles className="w-5 h-5" />
                </div>
                <div>
                  <h2 className="text-base font-bold text-slate-900">
                    CommerceCRM — RBAC Security Sign-In Gateway
                  </h2>
                  <p className="text-xs text-slate-500">
                    Policy Enforcement Point (PEP) · Select Intern, Analyst, or Manager access scope
                  </p>
                </div>
              </div>
              {session && (
                <button
                  onClick={() => setShowGateway(false)}
                  className="text-xs font-semibold text-slate-500 hover:text-slate-900 px-2.5 py-1 rounded-lg border border-slate-200 bg-white"
                >
                  Continue as {session.role}
                </button>
              )}
            </div>

            <div className="p-6 grid grid-cols-1 lg:grid-cols-12 gap-6">
              {/* Role Cards */}
              <div className="lg:col-span-7 space-y-3">
                <div className="text-xs font-bold uppercase tracking-wider text-slate-400">
                  1. Choose RBAC Role Scope
                </div>
                {(["intern", "analyst", "manager"] as Role[]).map((roleKey) => {
                  const prof = ROLE_PROFILES[roleKey];
                  const active = selectedRole === roleKey;
                  return (
                    <div
                      key={roleKey}
                      onClick={() => selectRoleCard(roleKey)}
                      className={`p-3.5 rounded-xl border cursor-pointer transition-all ${
                        active
                          ? "border-amber-400 bg-amber-50/50 ring-2 ring-amber-300/50"
                          : "border-slate-200 hover:border-slate-300 bg-white"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span
                            className={`text-xs font-bold uppercase px-2 py-0.5 rounded-md ${
                              roleKey === "manager"
                                ? "bg-emerald-100 text-emerald-800"
                                : roleKey === "analyst"
                                ? "bg-blue-100 text-blue-800"
                                : "bg-amber-100 text-amber-800"
                            }`}
                          >
                            {roleKey}
                          </span>
                          <span className="text-sm font-bold text-slate-900">{prof.title}</span>
                        </div>
                        {active && <Check className="w-4 h-4 text-amber-600 shrink-0" />}
                      </div>
                      <p className="text-xs text-slate-600 mt-1.5 leading-relaxed">{prof.summary}</p>
                      <div className="mt-2 flex flex-wrap gap-1.5 text-[11px]">
                        <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-600 font-mono">
                          ID: {prof.display_id}
                        </span>
                      </div>
                    </div>
                  );
                })}
              </div>

              {/* Verification Form + Quick Switch */}
              <div className="lg:col-span-5 flex flex-col justify-between bg-slate-50 rounded-xl border border-slate-200 p-4 space-y-4">
                <form onSubmit={handleSignIn} className="space-y-3">
                  <div className="text-xs font-bold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                    <Lock className="w-3.5 h-3.5" /> 2. Verify Operator Credentials
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">Operator ID</label>
                    <input
                      required
                      value={operatorId}
                      onChange={(e) => setOperatorId(e.target.value)}
                      className="w-full bg-white border border-slate-200 rounded-lg px-3 py-2 text-xs font-mono"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">Security PIN</label>
                    <input
                      required
                      type="password"
                      value={pin}
                      onChange={(e) => setPin(e.target.value)}
                      placeholder="Enter role PIN"
                      className="w-full bg-white border border-slate-200 rounded-lg px-3 py-2 text-xs font-mono"
                    />
                  </div>

                  <div>
                    <div className="flex items-center justify-between mb-1">
                      <label className="text-xs font-semibold text-slate-700">SVG Security CAPTCHA</label>
                      <button
                        type="button"
                        onClick={loadCaptcha}
                        className="inline-flex items-center gap-1 text-[11px] font-semibold text-slate-600 hover:text-slate-900"
                      >
                        <RefreshCw className="w-3 h-3" /> Refresh
                      </button>
                    </div>
                    {captchaSvg && (
                      <div
                        className="mb-2 rounded-lg overflow-hidden border border-slate-200 bg-white flex justify-center py-1"
                        dangerouslySetInnerHTML={{ __html: captchaSvg }}
                      />
                    )}
                    <input
                      required
                      value={captchaInput}
                      onChange={(e) => setCaptchaInput(e.target.value.toUpperCase())}
                      placeholder="Enter 6-character code"
                      className="w-full bg-white border border-slate-200 rounded-lg px-3 py-2 text-xs font-mono tracking-widest uppercase"
                    />
                  </div>

                  {authError && (
                    <div className="flex items-start gap-2 p-2.5 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-700">
                      <ShieldAlert className="w-4 h-4 shrink-0 mt-0.5" />
                      <span>{authError}</span>
                    </div>
                  )}

                  <button
                    disabled={submitting}
                    type="submit"
                    className="w-full py-2.5 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold flex items-center justify-center gap-1.5 shadow-sm disabled:opacity-60"
                  >
                    <ShieldCheck className="w-4 h-4 text-amber-400" />
                    {submitting ? "Verifying..." : `Sign In as ${selectedRole.toUpperCase()}`}
                  </button>
                </form>

                {/* Instant Quick Switcher (shown only when ALLOW_DEMO_SWITCH=true) */}
                {allowDemoSwitch && (
                  <div className="pt-3 border-t border-slate-200 space-y-2">
                    <div className="text-[11px] font-semibold text-slate-500 flex items-center gap-1">
                      <UserCheck className="w-3.5 h-3.5" /> Quick Role Switcher (Demo Testing)
                    </div>
                    <div className="grid grid-cols-3 gap-1.5">
                      {(["intern", "analyst", "manager"] as Role[]).map((r) => (
                        <button
                          key={r}
                          type="button"
                          disabled={submitting}
                          onClick={() => quickSwitchRole(r)}
                          className="py-1.5 px-2 rounded-lg bg-white hover:bg-amber-50 border border-slate-200 hover:border-amber-300 text-xs font-semibold text-slate-700 capitalize transition-colors"
                        >
                          {r}
                        </button>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>
      )}
    </RbacContext.Provider>
  );
}
