import { Suspense, lazy, useEffect, useRef, useState } from 'react';
import { Check, ChevronLeft, Copy, Menu, MessageSquare, Moon, Phone, ShieldCheck, Sun, X } from 'lucide-react';
import ArrowRevealButton from '@/components/ArrowRevealButton';
import PhilcoCopilot from '@/components/PhilcoCopilot';
import CanvasCaptcha, { type CanvasCaptchaHandle } from '@/components/CanvasCaptcha';
import CorbelDashboard from '@/components/ui/corbel-sales-dashboard';
import {
  AUTH_SYNC_EVENT,
  ROLE_META,
  type AuthAccount,
  type TaskItem,
  type UserRole,
} from '@/data/philcoTypes';
import { IS_API_MODE, PHILCO_UNAUTHORIZED_EVENT, philcoApi } from '@/services';

const Globe = lazy(() => import('@/components/Globe'));

const SESSION_STORAGE_KEY = 'philco-session-v1';

interface SavedSession {
  email: string;
  dashboardView: string;
  previewRole: UserRole | null;
}

function readSavedSession(): SavedSession | null {
  if (typeof window === 'undefined') return null;
  try {
    const raw = window.sessionStorage.getItem(SESSION_STORAGE_KEY);
    return raw ? (JSON.parse(raw) as SavedSession) : null;
  } catch {
    return null;
  }
}

function writeSavedSession(session: SavedSession | null) {
  if (typeof window === 'undefined') return;
  try {
    if (!session) window.sessionStorage.removeItem(SESSION_STORAGE_KEY);
    else window.sessionStorage.setItem(SESSION_STORAGE_KEY, JSON.stringify(session));
  } catch {
    /* ignore storage failures */
  }
}

type ViewStage = 'start' | 'login' | 'main';
type ThemeMode = 'dark' | 'bright';

const OFFICE_HUBS = [
  { city: 'Mumbai', lat: 19.076, lng: 72.8777 },
  { city: 'Bengaluru', lat: 12.9716, lng: 77.5946 },
  { city: 'New Delhi', lat: 28.6139, lng: 77.209 },
  { city: 'Hyderabad', lat: 17.385, lng: 78.4867 },
  { city: 'Chennai', lat: 13.0827, lng: 80.2707 },
  { city: 'Pune', lat: 18.5204, lng: 73.8567 },
];

const OFFICE_HUB_MARKERS = OFFICE_HUBS.map(({ lat, lng }) => ({ lat, lng }));

const HR_PHONE = '+91 22 4000 0199';

export default function App() {
  const initialSession = useRef<SavedSession | null>(readSavedSession());

  const [authChecking, setAuthChecking] = useState<boolean>(IS_API_MODE);
  const [stage, setStage] = useState<ViewStage>('start');
  const [theme, setTheme] = useState<ThemeMode>(() => {
    const saved = localStorage.getItem('philco-theme');
    return saved === 'bright' ? 'bright' : 'dark';
  });
  const [menuOpen, setMenuOpen] = useState(false);
  const [hrModalOpen, setHrModalOpen] = useState(false);
  const [securityModalOpen, setSecurityModalOpen] = useState(false);
  const [copiedHr, setCopiedHr] = useState(false);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [loginError, setLoginError] = useState<string | null>(null);
  const [isSigningIn, setIsSigningIn] = useState(false);
  const [suggestionsOpen, setSuggestionsOpen] = useState(false);
  const [activeSuggestion, setActiveSuggestion] = useState(0);
  const [showDemoHelp, setShowDemoHelp] = useState(false);
  const [allAccounts, setAllAccounts] = useState<AuthAccount[]>([]);
  const [syncTick, setSyncTick] = useState(0);
  const [authUser, setAuthUser] = useState<AuthAccount | null>(null);
  const [previewRole, setPreviewRole] = useState<UserRole | null>(null);
  const [dashboardView, setDashboardView] = useState<string>('dashboard');
  const [copilotOpen, setCopilotOpen] = useState(false);
  const [copilotFocusTick, setCopilotFocusTick] = useState(0);
  const [copilotQuery, setCopilotQuery] = useState<{ text: string; id: number } | null>(null);
  const [liveTasks, setLiveTasks] = useState<TaskItem[]>([]);
  const [requestedView, setRequestedView] = useState<{ view: string; id: number } | null>(null);
  const [requestedOpenTask, setRequestedOpenTask] = useState<{ id: string; tick: number } | null>(null);
  const [advanceTaskRequest, setAdvanceTaskRequest] = useState<{ id: string; tick: number } | null>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const emailBoxRef = useRef<HTMLDivElement>(null);
  const passwordRef = useRef<HTMLInputElement>(null);
  const captchaRef = useRef<CanvasCaptchaHandle>(null);

  useEffect(() => {
    const bump = () => setSyncTick((t) => t + 1);
    window.addEventListener(AUTH_SYNC_EVENT, bump);
    return () => window.removeEventListener(AUTH_SYNC_EVENT, bump);
  }, []);

  useEffect(() => {
    const onUnauthorized = () => {
      writeSavedSession(null);
      setAuthUser(null);
      setPreviewRole(null);
      setCopilotOpen(false);
      setCopilotQuery(null);
      setEmail('');
      setPassword('');
      captchaRef.current?.reset();
      setLoginError('Session expired');
      setStage('login');
    };
    window.addEventListener(PHILCO_UNAUTHORIZED_EVENT, onUnauthorized);
    return () => window.removeEventListener(PHILCO_UNAUTHORIZED_EVENT, onUnauthorized);
  }, []);

  useEffect(() => {
    let active = true;
    if (IS_API_MODE) {
      setAuthChecking(true);
      void philcoApi
        .getMe()
        .then((res) => {
          if (!active) return;
          if (res?.user) {
            const saved = initialSession.current;
            const sameUser = saved && saved.email.toLowerCase() === res.user.email.toLowerCase();
            setAuthUser(res.user);
            setPreviewRole(res.user.role === 'manager' && sameUser ? saved.previewRole ?? null : null);
            setDashboardView(
              sameUser && saved.dashboardView
                ? saved.dashboardView
                : res.user.role === 'manager'
                  ? 'dashboard'
                  : 'orders'
            );
            setStage('main');
          } else {
            writeSavedSession(null);
            setAuthUser(null);
            setStage('login');
          }
        })
        .catch(() => {
          if (!active) return;
          setAuthUser(null);
          setStage('login');
        })
        .finally(() => {
          if (active) setAuthChecking(false);
        });
    } else {
      void philcoApi
        .listAccounts()
        .then((accounts) => {
          if (!active) return;
          setAllAccounts(accounts);
          const saved = initialSession.current;
          const matched = saved
            ? accounts.find((a) => a.email.toLowerCase() === saved.email.toLowerCase()) ?? null
            : null;
          if (matched) {
            setAuthUser(matched);
            setPreviewRole(matched.role === 'manager' ? saved?.previewRole ?? null : null);
            setDashboardView(
              saved?.dashboardView || (matched.role === 'manager' ? 'dashboard' : 'orders')
            );
            setStage('main');
          }
        })
        .catch(() => {});
    }
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (IS_API_MODE || syncTick === 0) return;
    void philcoApi.listAccounts().then(setAllAccounts).catch(() => {});
  }, [syncTick]);

  const role: UserRole =
    authUser ? (authUser.role === 'manager' && previewRole ? previewRole : authUser.role) : 'intern';

  useEffect(() => {
    if (stage === 'main' && authUser) {
      writeSavedSession({
        email: authUser.email,
        dashboardView,
        previewRole: authUser.role === 'manager' ? previewRole : null,
      });
    }
  }, [stage, authUser, dashboardView, previewRole]);

  const filteredAccounts = IS_API_MODE
    ? []
    : allAccounts.filter((acc) => {
        const q = email.trim().toLowerCase();
        if (!q) return true;
        return (
          acc.email.toLowerCase().includes(q) ||
          acc.role.includes(q) ||
          acc.displayName.toLowerCase().includes(q)
        );
      });

  const selectSuggestedAccount = (acc: AuthAccount) => {
    setEmail(acc.email);
    setLoginError(null);
    setSuggestionsOpen(false);
    window.setTimeout(() => passwordRef.current?.focus(), 0);
  };

  const isDashboardHome =
    role === 'manager' ? dashboardView === 'dashboard' : dashboardView === 'orders';

  const askPhilcoPrompt = (prompt: string) => {
    setCopilotQuery({ text: prompt, id: Date.now() + Math.random() });
    setCopilotOpen(true);
    setCopilotFocusTick((t) => t + 1);
  };

  const openPhilcoFromTop = () => {
    if (isDashboardHome && typeof window !== 'undefined' && window.matchMedia('(min-width: 1024px)').matches) {
      setCopilotFocusTick((t) => t + 1);
      return;
    }
    setCopilotOpen(true);
  };

  const isBright = theme === 'bright';

  useEffect(() => {
    localStorage.setItem('philco-theme', theme);
    document.body.style.backgroundColor = isBright ? '#ffffff' : '#000000';
    document.body.style.color = isBright ? '#000000' : '#ffffff';
  }, [theme, isBright]);

  useEffect(() => {
    const handlePointerDown = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setMenuOpen(false);
      }
      if (emailBoxRef.current && !emailBoxRef.current.contains(e.target as Node)) {
        setSuggestionsOpen(false);
      }
    };
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setMenuOpen(false);
        setHrModalOpen(false);
        setSecurityModalOpen(false);
        setSuggestionsOpen(false);
      }
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'j' && stage === 'main') {
        e.preventDefault();
        if (isDashboardHome && window.matchMedia('(min-width: 1024px)').matches) {
          setCopilotFocusTick((t) => t + 1);
        } else {
          setCopilotOpen((prev) => !prev);
        }
      }
    };
    document.addEventListener('mousedown', handlePointerDown);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('mousedown', handlePointerDown);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [stage, isDashboardHome]);

  const surfaceBg = isBright ? 'bg-white text-black' : 'bg-black text-white';
  const cardBg = isBright
    ? 'border-black/10 bg-neutral-50'
    : 'border-white/10 bg-neutral-950';
  const hairline = isBright ? 'border-black/10' : 'border-white/10';
  const mutedText = isBright ? 'text-neutral-600' : 'text-neutral-300';
  const subtleText = isBright ? 'text-neutral-500' : 'text-neutral-400';
  const primaryBtn = isBright
    ? 'bg-black text-white hover:bg-neutral-800'
    : 'bg-white text-black hover:bg-neutral-200';
  const inputCls = isBright
    ? 'border-black/15 bg-white text-black placeholder:text-neutral-400 focus:border-black/40'
    : 'border-white/20 bg-black text-white placeholder:text-neutral-500 focus:border-white/50';
  const menuPanelCls = isBright
    ? 'border-black/15 bg-white text-black divide-black/10'
    : 'border-white/20 bg-neutral-950 text-white divide-white/10';
  const menuItemHover = isBright ? 'hover:bg-neutral-100' : 'hover:bg-neutral-900';

  const topLeftMenu = (
    <div ref={menuRef} className="relative z-40">
      <button
        type="button"
        aria-label="Open menu"
        aria-expanded={menuOpen}
        onClick={() => setMenuOpen((prev) => !prev)}
        className={`flex h-9 w-9 cursor-pointer items-center justify-center border transition-colors ${
          menuOpen ? 'rounded-t-md border-b-0' : 'rounded-md'
        } ${
          isBright
            ? 'border-black/15 bg-white text-black hover:bg-neutral-100'
            : 'border-white/20 bg-black text-white hover:bg-neutral-900'
        }`}
      >
        {menuOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
      </button>

      {menuOpen && (
        <div
          role="menu"
          className={`absolute left-0 top-[35px] w-64 divide-y rounded-b-md rounded-tr-md border text-[13px] ${menuPanelCls}`}
        >
          <div className="flex items-center justify-between gap-2 px-3.5 py-2">
            <span className="flex items-center gap-2 font-medium">
              {isBright ? <Sun className="h-4 w-4 shrink-0" /> : <Moon className="h-4 w-4 shrink-0" />}
              Theme
            </span>
            <div
              role="group"
              aria-label="Theme"
              className={`inline-flex items-center rounded-md border p-0.5 ${
                isBright ? 'border-black/15 bg-neutral-100' : 'border-white/20 bg-black'
              }`}
            >
              <button
                type="button"
                aria-pressed={isBright}
                onClick={() => setTheme('bright')}
                className={`cursor-pointer rounded px-2 py-0.5 text-[11px] font-semibold transition-colors ${
                  isBright
                    ? 'bg-black text-white'
                    : 'text-neutral-400 hover:text-white'
                }`}
              >
                Light
              </button>
              <button
                type="button"
                aria-pressed={!isBright}
                onClick={() => setTheme('dark')}
                className={`cursor-pointer rounded px-2 py-0.5 text-[11px] font-semibold transition-colors ${
                  !isBright
                    ? 'bg-white text-black'
                    : 'text-neutral-600 hover:text-black'
                }`}
              >
                Dark
              </button>
            </div>
          </div>

          <button
            type="button"
            role="menuitem"
            onClick={() => {
              setMenuOpen(false);
              setHrModalOpen(true);
            }}
            className={`flex w-full cursor-pointer items-center justify-between px-3.5 py-2.5 text-left font-medium transition-colors ${menuItemHover}`}
          >
            <span className="flex items-center gap-2.5">
              <Phone className="h-4 w-4 shrink-0" />
              HR Support
            </span>
            <span className={`text-[11px] ${subtleText}`}>Desk</span>
          </button>

          <button
            type="button"
            role="menuitem"
            onClick={() => {
              setMenuOpen(false);
              setSecurityModalOpen(true);
            }}
            className={`flex w-full cursor-pointer items-center justify-between px-3.5 py-2.5 text-left font-medium transition-colors ${menuItemHover}`}
          >
            <span className="flex items-center gap-2.5">
              <ShieldCheck className="h-4 w-4 shrink-0" />
              Security &amp; Access
            </span>
            <span className={`text-[11px] ${subtleText}`}>Policy</span>
          </button>

          {stage === 'main' && (
            <button
              type="button"
              role="menuitem"
              onClick={() => {
                setMenuOpen(false);
                openPhilcoFromTop();
              }}
              className={`flex w-full cursor-pointer items-center justify-between px-3.5 py-2.5 text-left font-medium transition-colors ${menuItemHover}`}
            >
              <span className="flex items-center gap-2.5">
                <MessageSquare className="h-4 w-4 shrink-0" />
                Ask Philco
              </span>
              <span className={`text-[11px] ${subtleText}`}>⌘J</span>
            </button>
          )}

          <div className={`px-3.5 py-2 text-[11px] ${subtleText}`}>
            India Practice · IST (UTC+5:30)
          </div>
        </div>
      )}
    </div>
  );

  const securityModal = securityModalOpen && (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="sec-dialog-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-6"
    >
      <div className={`w-full max-w-md rounded-xl border p-6 ${cardBg}`}>
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 id="sec-dialog-title" className="text-lg font-semibold tracking-tight">
              Security &amp; Access Control
            </h2>
            <p className={`mt-1 text-sm ${mutedText}`}>
              Role-based clearance tiers enforced across Philco.
            </p>
          </div>
          <button
            type="button"
            aria-label="Close dialog"
            onClick={() => setSecurityModalOpen(false)}
            className={`cursor-pointer rounded-md p-1.5 transition-colors ${menuItemHover}`}
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <ul className={`mt-4 divide-y rounded-lg border text-[13px] ${hairline} ${isBright ? 'divide-black/10 bg-white' : 'divide-white/10 bg-black'}`}>
          <li className="px-3.5 py-2.5">
            <b className="font-semibold">Manager</b>
            <p className={`mt-0.5 text-[12px] ${mutedText}`}>
              Full access across Overview, Matters, Billing, Workflows, and Philco Activity logs.
            </p>
          </li>
          <li className="px-3.5 py-2.5">
            <b className="font-semibold">HR</b>
            <p className={`mt-0.5 text-[12px] ${mutedText}`}>
              Task Table, Client Directory, Compliance Messages, and sole authority to create or revoke login IDs.
            </p>
          </li>
          <li className="px-3.5 py-2.5">
            <b className="font-semibold">Intern</b>
            <p className={`mt-0.5 text-[12px] ${mutedText}`}>
              Strictly scoped to Task Team 1 assignments, templates, and reviewer threads.
            </p>
          </li>
        </ul>

        <div className="mt-5 flex justify-end">
          <button
            type="button"
            onClick={() => setSecurityModalOpen(false)}
            className={`cursor-pointer rounded-lg px-4 py-2 text-sm font-medium transition-colors ${primaryBtn}`}
          >
            Close
          </button>
        </div>
      </div>
    </div>
  );

  const hrModal = hrModalOpen && (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="hr-dialog-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-6"
    >
      <div className={`w-full max-w-sm rounded-xl border p-6 ${cardBg}`}>
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 id="hr-dialog-title" className="text-lg font-semibold tracking-tight">
              Human Resources Desk
            </h2>
            <p className={`mt-1 text-sm ${mutedText}`}>
              Direct support for HR and personnel inquiries.
            </p>
          </div>
          <button
            type="button"
            aria-label="Close dialog"
            onClick={() => setHrModalOpen(false)}
            className={`cursor-pointer rounded-lg p-1.5 transition-colors ${menuItemHover}`}
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div
          className={`mt-5 rounded-lg border px-4 py-3 ${
            isBright ? 'border-black/10 bg-white' : 'border-white/10 bg-black'
          }`}
        >
          <div className={`text-xs font-medium ${mutedText}`}>HR Support Line</div>
          <div className="mt-0.5 text-base font-semibold tracking-tight">
            {HR_PHONE}
          </div>
        </div>

        <div className="mt-5 flex items-center gap-3">
          <button
            type="button"
            onClick={() => {
              navigator.clipboard?.writeText(HR_PHONE).catch(() => {});
              setCopiedHr(true);
              setTimeout(() => setCopiedHr(false), 2000);
            }}
            className={`inline-flex flex-1 cursor-pointer items-center justify-center gap-2 rounded-lg px-4 py-2.5 text-sm font-medium transition-colors ${primaryBtn}`}
          >
            {copiedHr ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />}
            {copiedHr ? 'Copied' : 'Copy Number'}
          </button>
          <button
            type="button"
            onClick={() => setHrModalOpen(false)}
            className={`cursor-pointer rounded-lg border px-4 py-2.5 text-sm font-medium transition-colors ${
              isBright
                ? 'border-black/15 hover:bg-neutral-100'
                : 'border-white/15 hover:bg-white/10'
            }`}
          >
            Close
          </button>
        </div>
      </div>
    </div>
  );

  if (authChecking) {
    return (
      <div className={`min-h-screen flex items-center justify-center transition-colors ${surfaceBg}`}>
        <div className="text-center space-y-2">
          <p className="text-lg font-semibold tracking-tight">Philco</p>
          <p className={`text-xs ${subtleText}`}>Verifying session...</p>
        </div>
      </div>
    );
  }

  if (stage === 'login') {
    return (
      <div className={`min-h-screen flex flex-col transition-colors ${surfaceBg}`}>
        {hrModal}
        {securityModal}
        <header className={`border-b ${hairline}`}>
          <div className="mx-auto flex w-full max-w-6xl items-center justify-between px-6 py-4 sm:px-10">
            <div className="flex items-center gap-3">
              {topLeftMenu}
              <button
                type="button"
                onClick={() => setStage('start')}
                className={`inline-flex cursor-pointer items-center gap-1 text-sm transition-colors ${mutedText} hover:text-current`}
              >
                <ChevronLeft className="h-4 w-4" />
                Back
              </button>
            </div>
            <span className="text-xl sm:text-2xl font-semibold tracking-tight">Philco</span>
            <span className={`text-xs ${subtleText}`}>Authorized Portal</span>
          </div>
        </header>

        <main className="flex-1 flex items-center justify-center p-6">
          <form
            noValidate
            onSubmit={async (e) => {
              e.preventDefault();
              if (isSigningIn) return;
              if (!captchaRef.current?.validate()) {
                setLoginError('Human verification failed. Please enter the 6-character code shown.');
                return;
              }
              setIsSigningIn(true);
              try {
                const { user: matched } = await philcoApi.login({ email, password });
                setLoginError(null);
                setAuthUser(matched);
                setPreviewRole(null);
                setDashboardView(matched.role === 'manager' ? 'dashboard' : 'orders');
                setCopilotOpen(false);
                setCopilotQuery(null);
                setStage('main');
              } catch (err) {
                setLoginError(
                  err instanceof Error ? err.message : 'Invalid work email or password.'
                );
              } finally {
                setIsSigningIn(false);
              }
            }}
            className={`w-full max-w-sm rounded-xl border p-8 space-y-5 ${cardBg}`}
          >
            <div>
              <h1 className="text-xl font-semibold tracking-tight">
                Sign in to Philco
              </h1>
              <p className={`mt-1 text-sm ${mutedText}`}>
                Enter an authorized work ID provisioned by HR to continue.
              </p>
            </div>

            <div className="space-y-4">
              <div ref={emailBoxRef} className="relative">
                <label
                  htmlFor="email"
                  className="block text-xs font-medium mb-1.5 opacity-80"
                >
                  Work Email
                </label>
                <input
                  id="email"
                  type="email"
                  role="combobox"
                  aria-expanded={suggestionsOpen && filteredAccounts.length > 0}
                  aria-controls="work-email-suggestions"
                  aria-autocomplete="list"
                  autoComplete="off"
                  value={email}
                  onFocus={() => {
                    setActiveSuggestion(0);
                    setSuggestionsOpen(true);
                  }}
                  onChange={(e) => {
                    setEmail(e.target.value);
                    setActiveSuggestion(0);
                    setSuggestionsOpen(true);
                    if (loginError) setLoginError(null);
                  }}
                  onKeyDown={(e) => {
                    if (!suggestionsOpen || filteredAccounts.length === 0) return;
                    if (e.key === 'ArrowDown') {
                      e.preventDefault();
                      setActiveSuggestion((i) => (i + 1) % filteredAccounts.length);
                    } else if (e.key === 'ArrowUp') {
                      e.preventDefault();
                      setActiveSuggestion((i) => (i - 1 + filteredAccounts.length) % filteredAccounts.length);
                    } else if (e.key === 'Enter' && suggestionsOpen) {
                      const chosen = filteredAccounts[activeSuggestion];
                      if (chosen && email.trim().toLowerCase() !== chosen.email) {
                        e.preventDefault();
                        selectSuggestedAccount(chosen);
                      }
                    } else if (e.key === 'Escape') {
                      setSuggestionsOpen(false);
                    }
                  }}
                  placeholder="manager@philco.co"
                  className={`w-full rounded-lg border px-3.5 py-2.5 text-sm focus:outline-none ${inputCls}`}
                />

                {suggestionsOpen && filteredAccounts.length > 0 && (
                  <ul
                    id="work-email-suggestions"
                    role="listbox"
                    aria-label="Suggested work emails"
                    className={`absolute left-0 right-0 top-[calc(100%+6px)] z-30 max-h-60 overflow-y-auto rounded-xl border py-1 ${menuPanelCls}`}
                  >
                    {filteredAccounts.map((acc, idx) => {
                      const highlighted = idx === activeSuggestion;
                      return (
                        <li
                          key={acc.email}
                          role="option"
                          aria-selected={highlighted}
                          onMouseDown={(e) => {
                            e.preventDefault();
                            selectSuggestedAccount(acc);
                          }}
                          onMouseEnter={() => setActiveSuggestion(idx)}
                          className={`flex cursor-pointer items-center gap-3 px-3 py-2 text-left transition-colors ${
                            highlighted
                              ? isBright
                                ? 'bg-neutral-100'
                                : 'bg-white/10'
                              : ''
                          }`}
                        >
                          <span
                            className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-xs font-semibold ${
                              isBright
                                ? 'bg-black text-white'
                                : 'bg-white text-black'
                            }`}
                          >
                            {ROLE_META[acc.role].label.charAt(0)}
                          </span>
                          <span className="min-w-0 flex-1">
                            <span className="block truncate text-sm font-medium">
                              {acc.email}
                            </span>
                            <span className={`block text-[11px] ${mutedText}`}>
                              {acc.title}
                            </span>
                          </span>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </div>

              <div>
                <label
                  htmlFor="password"
                  className="block text-xs font-medium mb-1.5 opacity-80"
                >
                  Password
                </label>
                <input
                  ref={passwordRef}
                  id="password"
                  type="password"
                  value={password}
                  onChange={(e) => {
                    setPassword(e.target.value);
                    if (loginError) setLoginError(null);
                  }}
                  placeholder="••••••••"
                  className={`w-full rounded-lg border px-3.5 py-2.5 text-sm focus:outline-none ${inputCls}`}
                />
              </div>

              <CanvasCaptcha
                ref={captchaRef}
                isBright={isBright}
                onChange={() => {
                  if (loginError) setLoginError(null);
                }}
              />
            </div>

            {loginError && (
              <p
                role="alert"
                className={`rounded-lg border px-3 py-2 text-xs font-medium ${
                  isBright
                    ? 'border-red-300 bg-red-50 text-red-700'
                    : 'border-red-500/40 bg-red-950/60 text-red-300'
                }`}
              >
                {loginError}
              </p>
            )}

            <ArrowRevealButton
              label={isSigningIn ? 'Signing in...' : 'Login'}
              buttonType="submit"
              style={{ width: '100%' }}
              padding="6px 6px 6px 20px"
              gap={14}
              font={{ fontSize: '14px', fontWeight: 500, fontFamily: 'inherit' }}
              colors={{
                fill: isBright ? '#000000' : '#FFFFFF',
                textColor: isBright ? '#FFFFFF' : '#000000',
              }}
              border={{
                borderColor: isBright ? 'rgba(0,0,0,0.2)' : 'rgba(255,255,255,0.2)',
                borderStyle: 'solid',
                borderWidth: 1,
              }}
              icon={{
                type: 'icon',
                icon: 'arrow',
                side: 'right',
                size: 16,
                padding: 8,
                rounded: 100,
                background: isBright ? '#FFFFFF' : '#000000',
                color: isBright ? '#000000' : '#FFFFFF',
                restAngle: 0,
                hoverAngle: 0,
              }}
            />

            {!IS_API_MODE && (
              <div className={`border-t pt-3 ${hairline}`}>
                <button
                  type="button"
                  onClick={() => setShowDemoHelp((v) => !v)}
                  className={`cursor-pointer text-xs font-medium transition-colors ${mutedText} hover:text-current`}
                >
                  {showDemoHelp ? 'Hide authorized IDs' : 'View authorized IDs'}
                </button>

                {showDemoHelp && (
                  <div className={`mt-2.5 space-y-1.5 text-xs ${mutedText}`}>
                    {allAccounts.map((acc) => (
                      <div
                        key={acc.email}
                        className="flex items-center justify-between gap-2"
                      >
                        <span className="font-medium text-current">{acc.email}</span>
                        <span>pw: {acc.password}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </form>
        </main>

        <footer className={`border-t ${hairline}`}>
          <div className="mx-auto flex w-full max-w-6xl items-center justify-between px-6 py-4 text-xs sm:px-10">
            <span className={subtleText}>© 2026 Philco · Authorized Access</span>
            <button
              type="button"
              onClick={() => setHrModalOpen(true)}
              className={`cursor-pointer ${mutedText} hover:text-current transition-colors`}
            >
              HR Support
            </button>
          </div>
        </footer>
      </div>
    );
  }

  if (stage === 'main' && authUser) {
    return (
      <div className={`min-h-screen lg:h-[100dvh] lg:overflow-hidden flex flex-col transition-colors ${surfaceBg}`}>
        {hrModal}
        {securityModal}
        <div className={`relative z-40 border-b ${hairline}`}>
          <div className="mx-auto flex w-full max-w-[100rem] flex-wrap items-center justify-between gap-3 px-4 py-2.5 sm:px-6 lg:px-7">
            <div className="flex items-center gap-3">
              {topLeftMenu}
              <span className="text-xl font-bold leading-none tracking-tight">Philco</span>
              <span className={`hidden text-xs sm:inline ${subtleText}`}>
                {authUser.email}
              </span>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {authUser.role === 'manager' && (
                <div
                  role="group"
                  aria-label="Preview scope"
                  className={`inline-flex items-center gap-1 rounded-lg border p-0.5 ${
                    isBright ? 'border-black/15 bg-neutral-50' : 'border-white/15 bg-neutral-950'
                  }`}
                >
                  <span className={`px-1.5 text-[11px] font-medium max-md:hidden ${subtleText}`}>
                    Preview
                  </span>
                  {(['manager', 'hr', 'intern'] as const).map((r) => {
                    const active = role === r;
                    return (
                      <button
                        key={r}
                        type="button"
                        aria-pressed={active}
                        onClick={() => {
                          setPreviewRole(r === 'manager' ? null : r);
                          setDashboardView(r === 'manager' ? 'dashboard' : 'orders');
                        }}
                        className={`cursor-pointer rounded-md px-2 py-1 text-[11px] font-medium transition-colors ${
                          active
                            ? isBright
                              ? 'bg-black text-white'
                              : 'bg-white text-black'
                            : isBright
                              ? 'text-neutral-600 hover:text-black'
                              : 'text-neutral-400 hover:text-white'
                        }`}
                      >
                        {ROLE_META[r].label}
                      </button>
                    );
                  })}
                </div>
              )}

              {authUser.role !== 'manager' && (
                <span
                  className={`hidden sm:inline-flex items-center rounded-lg border px-2.5 py-1 text-xs font-medium ${
                    isBright ? 'border-black/15 bg-neutral-50 text-neutral-700' : 'border-white/15 bg-neutral-950 text-neutral-300'
                  }`}
                >
                  {authUser.title}
                </span>
              )}

              <button
                type="button"
                onClick={openPhilcoFromTop}
                className={`inline-flex cursor-pointer items-center gap-2 rounded-lg px-3.5 py-1.5 text-xs font-medium transition-colors ${primaryBtn}`}
              >
                <MessageSquare className="h-3.5 w-3.5" />
                Ask Philco
              </button>

              <button
                type="button"
                onClick={() => {
                  void philcoApi.logout().catch(() => {});
                  writeSavedSession(null);
                  setAuthUser(null);
                  setPreviewRole(null);
                  setCopilotOpen(false);
                  setCopilotQuery(null);
                  setEmail('');
                  setPassword('');
                  setLoginError(null);
                  captchaRef.current?.reset();
                  setStage('login');
                }}
                className={`cursor-pointer px-2 py-1.5 text-xs font-medium transition-colors ${mutedText} hover:text-current`}
              >
                Sign out
              </button>
            </div>
          </div>
        </div>

        <div className="flex flex-1 min-h-0 min-w-0">
          <CorbelDashboard
            storeName="Philco"
            ownerName={authUser.displayName}
            ownerEmail={authUser.email}
            role={role}
            initialView={dashboardView}
            requestedView={requestedView}
            requestedOpenTask={requestedOpenTask}
            advanceTaskRequest={advanceTaskRequest}
            onTasksChange={setLiveTasks}
            onAccountUpdate={setAuthUser}
            onAskPhilco={askPhilcoPrompt}
            onViewChange={(v) => {
              setDashboardView(v);
              setCopilotOpen(false);
            }}
            palette="mono"
            theme={isBright ? 'light' : 'dark'}
            className="min-h-0 min-w-0 flex-1 lg:!h-full"
          />

          <PhilcoCopilot
            docked={isDashboardHome}
            open={copilotOpen}
            onClose={() => setCopilotOpen(false)}
            role={role}
            userName={authUser.displayName}
            userEmail={authUser.email}
            userTeam={authUser.team}
            liveTasks={liveTasks}
            onAdvanceTask={(taskId) => setAdvanceTaskRequest({ id: taskId, tick: Date.now() + Math.random() })}
            onOpenTask={(taskId) => setRequestedOpenTask({ id: taskId, tick: Date.now() + Math.random() })}
            onNavigate={(view) => setRequestedView({ view, id: Date.now() + Math.random() })}
            onFlagBlocker={(taskId) => {
              void philcoApi.logInteraction({
                userName: authUser.displayName,
                userEmail: authUser.email,
                role,
                query: `Flagged blocker on ${taskId}`,
                responseTitle: `Blocker escalated for ${taskId}`,
                responseSummary: `Flagged by ${authUser.displayName} via Philco Copilot for manager/reviewer attention.`,
                restricted: false,
                flagged: true,
                taskId,
              }).catch(() => {});
              setRequestedView({ view: 'messages', id: Date.now() + Math.random() });
            }}
            isBright={isBright}
            initialQuery={copilotQuery}
            focusTick={copilotFocusTick}
          />
        </div>
      </div>
    );
  }

  return (
    <div className={`min-h-screen w-full flex flex-col transition-colors ${surfaceBg}`}>
      {hrModal}
      {securityModal}

      {/* Formal Header */}
      <header className={`border-b ${hairline}`}>
        <div className="mx-auto flex w-full max-w-6xl items-center justify-between px-6 py-4 sm:px-10">
          <div className="flex items-center gap-3">
            {topLeftMenu}
            <span className="text-lg font-bold leading-none tracking-tight">Philco</span>
          </div>

          <span className={`text-xs font-medium tracking-wide uppercase ${subtleText}`}>
            Authorized Portal
          </span>
        </div>
      </header>

      {/* Balanced Architectural Split Layout */}
      <main className="mx-auto flex w-full max-w-6xl flex-1 items-stretch px-6 sm:px-10">
        <div className={`grid w-full grid-cols-1 lg:grid-cols-12 border-x ${hairline}`}>
          {/* Left: Brand Identity + Formal Subtitle + Login */}
          <div
            className={`flex flex-col justify-center border-b p-8 sm:p-12 lg:col-span-6 lg:border-b-0 lg:border-r ${hairline}`}
          >
            <p className={`text-xs font-medium ${subtleText}`}>
              Internal Workspace
            </p>

            <h1 className="mt-4 text-5xl sm:text-6xl font-semibold tracking-tight leading-none">
              Philco
            </h1>

            <p className={`mt-5 max-w-md text-base leading-relaxed ${mutedText}`}>
              Internal task, workflow, and knowledge portal for Managers, HR, and Interns.
            </p>

            <div className="mt-8 flex items-center gap-4">
              <ArrowRevealButton
                label="Login"
                onClick={() => setStage('login')}
                padding="6px 6px 6px 20px"
                gap={14}
                font={{ fontSize: '14px', fontWeight: 500, fontFamily: 'inherit' }}
                colors={{
                  fill: isBright ? '#000000' : '#FFFFFF',
                  textColor: isBright ? '#FFFFFF' : '#000000',
                }}
                border={{
                  borderColor: isBright ? 'rgba(0,0,0,0.2)' : 'rgba(255,255,255,0.2)',
                  borderStyle: 'solid',
                  borderWidth: 1,
                }}
                icon={{
                  type: 'icon',
                  icon: 'arrow',
                  side: 'right',
                  size: 16,
                  padding: 8,
                  rounded: 100,
                  background: isBright ? '#FFFFFF' : '#000000',
                  color: isBright ? '#000000' : '#FFFFFF',
                  restAngle: 0,
                  hoverAngle: 0,
                }}
              />
              <button
                type="button"
                onClick={() => setHrModalOpen(true)}
                className={`cursor-pointer rounded-full border px-4 py-2.5 text-sm font-medium transition-colors ${
                  isBright
                    ? 'border-black/15 text-neutral-700 hover:bg-neutral-100 hover:text-black'
                    : 'border-white/15 text-neutral-300 hover:bg-white/10 hover:text-white'
                }`}
              >
                HR Support
              </button>
            </div>
          </div>

          {/* Right: Pitch-Black Globe + Connected India Offices */}
          <div className="flex flex-col items-center justify-center p-8 sm:p-12 lg:col-span-6">
            <div className="h-[260px] w-[260px] sm:h-[320px] sm:w-[320px]">
              <Suspense
                fallback={
                  <div className="h-full w-full rounded-full border border-neutral-800 bg-black" aria-hidden="true" />
                }
              >
                <Globe
                  speed={1.4}
                  smoothing={8}
                  scale={9.2}
                  dots={{
                    color: '#ffffff',
                    size: 6,
                    density: 8,
                    allDots: false,
                  }}
                  oceanColor="#000000"
                  outlineColor="#a1a1aa"
                  showOutline={true}
                  graticuleColor="#27272a"
                  showGrid={true}
                  outlineWidth={1}
                  stopOnHover={true}
                  markerConfig={{
                    markers: OFFICE_HUB_MARKERS,
                    color: '#ffffff',
                    size: 45,
                  }}
                />
              </Suspense>
            </div>

            <div className={`mt-6 w-full max-w-sm border-t pt-4 text-center ${hairline}`}>
              <p className={`text-[11px] font-medium ${subtleText}`}>
                Connected India Offices
              </p>
              <p className={`mt-1.5 text-xs leading-relaxed ${mutedText}`}>
                {OFFICE_HUBS.map((hub) => hub.city).join(' · ')}
              </p>
            </div>
          </div>
        </div>
      </main>

      {/* Formal Footer */}
      <footer className={`border-t ${hairline}`}>
        <div className="mx-auto flex w-full max-w-6xl flex-wrap items-center justify-between gap-4 px-6 py-4 text-xs sm:px-10">
          <span className={subtleText}>
            © 2026 Philco · Confidential Internal System
          </span>

          <div className="flex items-center gap-6">
            <button
              type="button"
              onClick={() => setHrModalOpen(true)}
              className={`cursor-pointer transition-colors ${mutedText} hover:text-current`}
            >
              HR Support
            </button>
            <button
              type="button"
              onClick={() => setStage('login')}
              className={`cursor-pointer transition-colors ${mutedText} hover:text-current`}
            >
              Login
            </button>
          </div>
        </div>
      </footer>
    </div>
  );
}
