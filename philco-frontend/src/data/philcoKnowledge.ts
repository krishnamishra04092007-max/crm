import rawDataset from './lawFirmDataset.json';

export type UserRole = 'manager' | 'hr' | 'intern';

export interface AuthAccount {
  email: string;
  password: string;
  role: UserRole;
  displayName: string;
  title: string;
  team?: string;
}

export const AUTH_ACCOUNTS: AuthAccount[] = [
  {
    email: 'manager@philco.co',
    password: '12345678',
    role: 'manager',
    displayName: 'Mara Vance',
    title: 'Managing Partner · Full Access',
    team: 'Management',
  },
  {
    email: 'hr@philco.co',
    password: '12345678',
    role: 'hr',
    displayName: 'Hannah Reed',
    title: 'HR Operations · Partial Access',
    team: 'HR Operations',
  },
  {
    email: 'intern@philco.co',
    password: '12345678',
    role: 'intern',
    displayName: 'Ian Patel',
    title: 'Task Team 1 · Task Access Only',
    team: 'Task Team 1',
  },
];

export function roleLabelToUserRole(roleLabel: string): UserRole {
  const lower = roleLabel.toLowerCase();
  if (lower.includes('intern') || lower.includes('paralegal')) return 'intern';
  if (lower.includes('hr')) return 'hr';
  return 'manager';
}

export function buildAccountTitle(role: UserRole, roleLabel?: string): string {
  if (role === 'intern') return `${roleLabel || 'Task Team 1'} · Task Access Only`;
  if (role === 'hr') return `${roleLabel || 'HR Operations'} · Partial Access`;
  return `${roleLabel || 'Managing Partner'} · Full Access`;
}

const STORAGE_ACCOUNTS = 'philco-registered-accounts-v1';
const STORAGE_AUDIT = 'philco-audit-log-v1';
export const AUTH_SYNC_EVENT = 'philco-auth-updated';
export const PHILCO_AUDIT_EVENT = 'philco-audit-updated';

function readStored<T>(key: string): T[] {
  if (typeof window === 'undefined') return [];
  try {
    const raw = window.localStorage.getItem(key);
    return raw ? (JSON.parse(raw) as T[]) : [];
  } catch {
    return [];
  }
}

function writeStored<T>(key: string, items: T[]) {
  if (typeof window === 'undefined') return;
  try {
    window.localStorage.setItem(key, JSON.stringify(items));
    window.dispatchEvent(new Event(AUTH_SYNC_EVENT));
  } catch {
    /* ignore storage quota failures */
  }
}

export function getAllAccounts(): AuthAccount[] {
  const custom = readStored<AuthAccount>(STORAGE_ACCOUNTS);
  const byEmail = new Map<string, AuthAccount>();
  for (const acc of AUTH_ACCOUNTS) byEmail.set(acc.email.toLowerCase(), acc);
  for (const acc of custom) byEmail.set(acc.email.toLowerCase(), acc);
  return Array.from(byEmail.values());
}

export function createUserByHr(opts: {
  creatorRole: UserRole;
  email: string;
  roleLabel: string;
  displayName?: string;
  password: string;
  starterTeam?: string;
}): {
  error?: string;
  account?: AuthAccount;
} {
  if (opts.creatorRole !== 'hr') {
    return { error: 'Only HR Operations can create user logins.' };
  }
  const email = opts.email.trim().toLowerCase();
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email)) {
    return { error: 'Enter a valid work email like reva@philco.co' };
  }
  if (getAllAccounts().some((a) => a.email.toLowerCase() === email)) {
    return { error: 'That work email already has an active login' };
  }
  const pwd = opts.password.trim();
  if (pwd.length < 4) {
    return { error: 'Password must be at least 4 characters.' };
  }

  const role = roleLabelToUserRole(opts.roleLabel);
  const title = buildAccountTitle(role, opts.roleLabel);
  const team =
    opts.starterTeam?.trim() ||
    (role === 'intern' ? 'Task Team 1' : role === 'hr' ? 'HR Operations' : 'Management');
  const account: AuthAccount = {
    email,
    password: pwd,
    role,
    displayName: opts.displayName?.trim() || email.split('@')[0] || email,
    title,
    team,
  };
  const next = [...readStored<AuthAccount>(STORAGE_ACCOUNTS), account];
  writeStored(STORAGE_ACCOUNTS, next);
  return { account };
}

export function revokeAccountByHr(creatorRole: UserRole, emailInput: string) {
  if (creatorRole !== 'hr') return;
  const email = emailInput.trim().toLowerCase();
  if (AUTH_ACCOUNTS.some((a) => a.email.toLowerCase() === email)) return;
  writeStored(
    STORAGE_ACCOUNTS,
    readStored<AuthAccount>(STORAGE_ACCOUNTS).filter((a) => a.email.toLowerCase() !== email)
  );
}

export function updateUserPassword(opts: {
  email: string;
  currentPassword: string;
  newPassword: string;
}): { error?: string; account?: AuthAccount } {
  const email = opts.email.trim().toLowerCase();
  const existing = authenticateUser(email, opts.currentPassword);
  if (!existing) {
    return { error: 'Current password is incorrect.' };
  }
  if (opts.newPassword.length < 4) {
    return { error: 'New password must be at least 4 characters.' };
  }
  if (opts.newPassword === opts.currentPassword) {
    return { error: 'New password must be different from your current password.' };
  }
  const updated: AuthAccount = { ...existing, password: opts.newPassword };
  const others = readStored<AuthAccount>(STORAGE_ACCOUNTS).filter(
    (a) => a.email.toLowerCase() !== email
  );
  writeStored(STORAGE_ACCOUNTS, [...others, updated]);
  return { account: updated };
}

export function authenticateUser(
  emailInput: string,
  passwordInput: string
): AuthAccount | null {
  const normalizedEmail = emailInput.trim().toLowerCase();
  const match = getAllAccounts().find((acc) => acc.email.toLowerCase() === normalizedEmail);
  if (!match || match.password !== passwordInput) {
    return null;
  }
  return match;
}

export interface RoleMeta {
  id: UserRole;
  label: string;
  clearanceLabel: string;
  scopeSummary: string;
  suggestedPrompts: string[];
}

export const ROLE_META: Record<UserRole, RoleMeta> = {
  manager: {
    id: 'manager',
    label: 'Manager',
    clearanceLabel: 'Full Access · Partners, Teams & HR',
    scopeSummary:
      'Cleared for all practice areas (Litigation & Corporate), Task Team 1 & 2 matters, HR compliance, and billable analytics.',
    suggestedPrompts: [
      'Summarize Task Team 1 progress & blockers',
      'What is the status of Bar & NDA compliance?',
      'Show T-201 Retainer & Utilization Audit details',
      'Which filings require Partner sign-off this week?',
    ],
  },
  hr: {
    id: 'hr',
    label: 'HR',
    clearanceLabel: 'HR Scope · Personnel, Bar & Policies',
    scopeSummary:
      'Cleared for cohort onboarding, Bar/CLE compliance, NDA verification, leave policies, and personnel guidelines.',
    suggestedPrompts: [
      'Show HR-101 Bar & CLE Compliance Audit details',
      'What is the standard intern leave & hours policy?',
      'Show HR-102 Cohort Onboarding & Conflict Sign-Off',
      'List required Day-1 verification documents',
    ],
  },
  intern: {
    id: 'intern',
    label: 'Intern',
    clearanceLabel: 'Scoped · Task Team 1 Only',
    scopeSummary:
      'Cleared exclusively for Task Team 1 assignments, filing templates, citation guides, and team reviewers.',
    suggestedPrompts: [
      'How do I complete T-101 Workstation & Conflict Setup?',
      'What is required for T-102 Confidentiality & NDA?',
      'Walk me through T-103 Discovery Review Brief',
      'How do I verify citations for T-105 Case Law Check?',
    ],
  },
};

export type PracticeChannel = 'litigation' | 'corporate' | 'hr';
export type TaskStatus = 'assigned' | 'in_progress' | 'in_review' | 'approved' | 'filed';

export interface TaskItem {
  id: string;
  team: 'Task Team 1' | 'Task Team 2' | 'HR Operations';
  matterId?: string;
  matter: string;
  title: string;
  practice: PracticeChannel;
  status: TaskStatus;
  owner: string;
  assignee?: string;
  office: string;
  hue: number;
  placedMinutesAgo: number;
  hoursLogged: number;
  hourlyRateUsd?: number;
  due: string;
  summary: string;
  steps: string[];
  resources: string[];
  reviewer: string;
}

export const LAW_FIRM_DATASET = rawDataset;

export type BillingCurrency = 'INR' | 'USD';
export const USD_TO_INR = rawDataset.metadata.usdToInrRate ?? 85;

export function formatMoneyAmount(
  amountUsd: number,
  currency: BillingCurrency,
  compact = false
): string {
  if (currency === 'USD') {
    if (compact && Math.abs(amountUsd) >= 1000) {
      return `$${(amountUsd / 1000).toFixed(1)}k`;
    }
    return `$${Math.round(amountUsd).toLocaleString('en-US')}`;
  }
  const inr = Math.round(amountUsd * USD_TO_INR);
  if (compact) {
    if (Math.abs(inr) >= 10000000) return `₹${(inr / 10000000).toFixed(2)} Cr`;
    if (Math.abs(inr) >= 100000) return `₹${(inr / 100000).toFixed(1)} L`;
  }
  return `₹${inr.toLocaleString('en-IN')}`;
}

export const TASK_STATUS_LABEL: Record<TaskStatus, string> = {
  assigned: 'Assigned',
  in_progress: 'In Progress',
  in_review: 'In Review',
  approved: 'Approved',
  filed: 'Completed',
};

export interface PhilcoAuditEntry {
  id: string;
  timestamp: number;
  userName: string;
  userEmail: string;
  role: UserRole;
  query: string;
  responseTitle: string;
  responseSummary: string;
  restricted: boolean;
  flagged?: boolean;
  taskId?: string;
}

const NOW_REF = Date.now();
const SEED_AUDIT_LOG: PhilcoAuditEntry[] = [
  {
    id: 'aud-1',
    timestamp: NOW_REF - 11 * 60 * 1000,
    userName: 'Ian Patel',
    userEmail: 'intern@philco.co',
    role: 'intern',
    query: 'Walk me through T-103 Discovery Review Brief',
    responseTitle: 'T-103: Discovery Document Review Brief',
    responseSummary: 'Provided Task Team 1 exhibit binder checklist, Bates numbering format, and reviewer routing to Rohan Kulkarni.',
    restricted: false,
    taskId: 'T-103',
  },
  {
    id: 'aud-2',
    timestamp: NOW_REF - 28 * 60 * 1000,
    userName: 'Ian Patel',
    userEmail: 'intern@philco.co',
    role: 'intern',
    query: 'Show Indus Bio Series C term sheet and retainer fee',
    responseTitle: 'Access Restricted',
    responseSummary: 'Blocked under Policy ENF-01: Intern clearance is scoped strictly to Task Team 1 assignments.',
    restricted: true,
  },
  {
    id: 'aud-3',
    timestamp: NOW_REF - 54 * 60 * 1000,
    userName: 'Hannah Reed',
    userEmail: 'hr@philco.co',
    role: 'hr',
    query: 'Show HR-101 Bar & CLE Compliance Audit details',
    responseTitle: 'HR-101: Bar Council Enrollment & AOR Audit',
    responseSummary: 'Surfaced enrollment verification steps, State Bar renewal uploads, and Oct 30 IST deadline.',
    restricted: false,
    taskId: 'HR-101',
  },
  {
    id: 'aud-4',
    timestamp: NOW_REF - 2 * 60 * 60 * 1000,
    userName: 'Hannah Reed',
    userEmail: 'hr@philco.co',
    role: 'hr',
    query: 'What is the standard intern leave & hours policy?',
    responseTitle: 'Standard IST Hours & Leave Policy',
    responseSummary: 'Shared 9:30 AM – 6:30 PM IST schedule, 5-day planned leave notice, and Friday 3 PM time-entry cutoff.',
    restricted: false,
  },
  {
    id: 'aud-5',
    timestamp: NOW_REF - 3 * 60 * 60 * 1000,
    userName: 'Ian Patel',
    userEmail: 'intern@philco.co',
    role: 'intern',
    query: 'How do I verify citations for T-105 Case Law Check?',
    responseTitle: 'T-105: Statutory & Case Law Citation Verification',
    responseSummary: 'Shared SCC Online / Manupatra checklist, neutral citation formatting, and bench-order notes.',
    restricted: false,
    taskId: 'T-105',
  },
  {
    id: 'aud-6',
    timestamp: NOW_REF - 4 * 60 * 60 * 1000,
    userName: 'Mara Vance',
    userEmail: 'manager@philco.co',
    role: 'manager',
    query: 'Which filings require Partner sign-off this week?',
    responseTitle: 'Practice Operations & Partner Sign-Off Brief',
    responseSummary: 'Summarized T-201 WIP audit, T-202 Indus Bio SHA redline, T-103 discovery brief, and HR-101 audit.',
    restricted: false,
  },
];

export function getAuditLog(): PhilcoAuditEntry[] {
  const stored = readStored<PhilcoAuditEntry>(STORAGE_AUDIT);
  return stored.length > 0 ? stored : SEED_AUDIT_LOG;
}

export function logPhilcoInteraction(entry: Omit<PhilcoAuditEntry, 'id' | 'timestamp'>): PhilcoAuditEntry {
  const full: PhilcoAuditEntry = {
    ...entry,
    id: `aud-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
    timestamp: Date.now(),
  };
  const current = getAuditLog();
  const next = [full, ...current].slice(0, 120);
  if (typeof window !== 'undefined') {
    try {
      window.localStorage.setItem(STORAGE_AUDIT, JSON.stringify(next));
      window.dispatchEvent(new Event(PHILCO_AUDIT_EVENT));
    } catch {
      /* ignore quota failures */
    }
  }
  return full;
}

export function clearAuditLog() {
  if (typeof window !== 'undefined') {
    try {
      window.localStorage.removeItem(STORAGE_AUDIT);
      window.dispatchEvent(new Event(PHILCO_AUDIT_EVENT));
    } catch {
      /* ignore storage errors */
    }
  }
}

export function mapResourceToView(resource: string, role: UserRole): string {
  const r = resource.toLowerCase();
  if (r.includes('handbook') || r.includes('guide') || r.includes('policy') || r.includes('checklist') || r.includes('template') || r.includes('scc') || r.includes('manupatra')) {
    return 'help';
  }
  if (r.includes('hr support') || r.includes('message') || r.includes('desk') || r.includes('mail')) {
    return 'messages';
  }
  if (r.includes('wip') || r.includes('utilization') || r.includes('ledger') || r.includes('analytics')) {
    return role === 'manager' ? 'analytics' : 'orders';
  }
  if (r.includes('matter') || r.includes('deal') || r.includes('vault') || r.includes('binder') || r.includes('exhibit')) {
    return role === 'manager' ? 'products' : 'orders';
  }
  if (r.includes('client') || r.includes('compliance')) {
    return role === 'intern' ? 'orders' : 'customers';
  }
  return 'orders';
}

export const TASK_TABLE: TaskItem[] = rawDataset.tasks as TaskItem[];

export interface CopilotResponse {
  title: string;
  badge: string;
  restricted?: boolean;
  body: string;
  spoken?: string;
  bullets?: string[];
  resources?: string[];
  meta?: string;
  taskId?: string;
  taskStatus?: TaskStatus;
  taskStatusLabel?: string;
}

function matchesAny(text: string, terms: string[]): boolean {
  return terms.some((t) => text.includes(t));
}

function matchesWord(text: string, words: string[]): boolean {
  return words.some((w) => new RegExp(`\\b${w}\\b`, 'i').test(text));
}

export function getVisibleTasks(role: UserRole, source: TaskItem[] = TASK_TABLE): TaskItem[] {
  if (role === 'manager') return source;
  if (role === 'hr') {
    return source.filter(
      (t) => t.team === 'HR Operations' || t.id === 'T-101' || t.id === 'T-102'
    );
  }
  return source.filter((t) => t.team === 'Task Team 1');
}

export function queryPhilco(
  rawQuery: string,
  role: UserRole,
  liveSource: TaskItem[] = TASK_TABLE,
  userName?: string
): CopilotResponse {
  const q = rawQuery.trim().toLowerCase();
  const firstName = userName?.trim().split(/\s+/)[0];
  const hey = firstName ? `Hey ${firstName}` : 'Hey there';
  const visible = getVisibleTasks(role, liveSource);

  // 1. Friendly greetings & everyday office-mate small talk
  if (
    matchesWord(q, ['hi', 'hello', 'hey', 'hii', 'yo', 'namaste']) &&
    q.split(/\s+/).length <= 5
  ) {
    const openCount = visible.filter((t) => t.status !== 'filed').length;
    return {
      title: `${hey}, good to hear from you`,
      badge: `Philco · ${ROLE_META[role].label} Desk`,
      body: `${hey}! I'm Philco, your office mate here. You currently have ${openCount} open task${openCount === 1 ? '' : 's'} cleared for your workspace. What can I help you knock out first?`,
      spoken: `${hey}! Good to hear from you. I'm Philco, your office mate. You have ${openCount} open ${openCount === 1 ? 'task' : 'tasks'} right now. Just tell me what you need help with!`,
      bullets: ROLE_META[role].suggestedPrompts.slice(0, 3),
      meta: 'Tip: ask by Task ID, deadline, reviewer, or handbook topic.',
    };
  }

  if (matchesAny(q, ['good morning', 'good afternoon', 'good evening'])) {
    const greet = q.includes('morning')
      ? 'Good morning'
      : q.includes('afternoon')
        ? 'Good afternoon'
        : 'Good evening';
    const nextTask = visible.find((t) => t.status !== 'filed') ?? visible[0];
    return {
      title: `${greet}${firstName ? `, ${firstName}` : ''}`,
      badge: 'Philco · Office Mate',
      body: nextTask
        ? `${greet}! Hope your day is going smoothly. If you're looking for a good place to start, ${nextTask.id} (${nextTask.title}) is currently ${TASK_STATUS_LABEL[nextTask.status]} and due ${nextTask.due}.`
        : `${greet}! Hope your day is going well. Everything on your list looks clear right now. How can I help?`,
      spoken: nextTask
        ? `${greet}${firstName ? `, ${firstName}` : ''}! Hope your day is going smoothly. A great place to start is ${nextTask.title}, which is due ${nextTask.due}. Want me to walk you through the steps?`
        : `${greet}${firstName ? `, ${firstName}` : ''}! Hope your day is going great. How can I help you today?`,
      taskId: nextTask?.id,
      taskStatus: nextTask?.status,
      taskStatusLabel: nextTask ? TASK_STATUS_LABEL[nextTask.status] : undefined,
      meta: 'All task deadlines are shown in IST.',
    };
  }

  if (matchesAny(q, ['how are you', "how's it going", 'whats up', "what's up"])) {
    return {
      title: 'Doing great, ready to help',
      badge: 'Philco · Office Mate',
      body: "Doing great, thanks for asking! I'm right here with your tasks, deadlines, templates, and handbook notes whenever you need a hand. What are we working on?",
      spoken: "I'm doing great, thanks for asking! I'm right here with your tasks, deadlines, and handbook notes whenever you need a hand. What are we working on today?",
      meta: 'Friendly reminder: you can also click any task pill above.',
    };
  }

  if (matchesAny(q, ['thank you', 'thanks', 'appreciate it', 'awesome', 'perfect', 'great job', 'got it'])) {
    return {
      title: 'Anytime!',
      badge: 'Philco · Office Mate',
      body: `Happy to help${firstName ? `, ${firstName}` : ''}! Just ping me anytime you need a task walkthrough, deadline check, or reviewer contact.`,
      spoken: `Anytime${firstName ? `, ${firstName}` : ''}! Just give me a shout whenever you need anything else. You've got this!`,
    };
  }

  if (matchesAny(q, ['who are you', 'what are you', 'what can you do', 'about yourself', 'introduce yourself', 'what is philco'])) {
    return {
      title: "I'm Philco, your office mate",
      badge: `Cleared for ${ROLE_META[role].label}`,
      body:
        role === 'intern'
          ? "I'm Philco, your built-in office teammate. I keep all your Task Team 1 instructions, templates, citation checklists, deadlines, and reviewer details in one place so you don't have to keep chasing HR or your manager."
          : role === 'hr'
            ? "I'm Philco, your workspace teammate for HR Operations. I help with onboarding verifications, Bar and CLE audits, leave policies, and day-to-day cohort readiness."
            : "I'm Philco, your workspace teammate across the entire practice. I can brief you on tasks, active matters, clients, HR compliance, billing benchmarks, and team activity.",
      spoken:
        role === 'intern'
          ? "I'm Philco, your office mate! Think of me as the teammate who always has the task instructions, templates, and deadlines handy so you never feel stuck waiting for HR or your manager."
          : "I'm Philco, your friendly office mate! I help you stay on top of tasks, deadlines, handbook policies, and team updates all in one place.",
      bullets: ROLE_META[role].suggestedPrompts.slice(0, 3),
    };
  }

  if (matchesAny(q, ['where do i start', 'first day', 'start first', 'what should i do first', 'new here', 'help me start'])) {
    const first = visible.find((t) => t.status !== 'filed') ?? visible[0];
    return {
      title: 'Your best starting point',
      badge: `Day-1 Guide · ${ROLE_META[role].label}`,
      body: first
        ? `Let's take it one step at a time! Start with ${first.id}: ${first.title}. It's currently ${TASK_STATUS_LABEL[first.status]} and due ${first.due}. Your reviewer is ${first.reviewer}.`
        : "You're all caught up on your active tasks! Let me know if you'd like to check the handbook.",
      spoken: first
        ? `No stress, let's take it one step at a time! Your best first move is ${first.title}. It's due ${first.due}, and ${first.reviewer} is your reviewer. Want me to read the steps?`
        : "You're all caught up! Ask me anything about the handbook or policies if you'd like to review.",
      bullets: first?.steps,
      resources: first?.resources,
      taskId: first?.id,
      taskStatus: first?.status,
      taskStatusLabel: first ? TASK_STATUS_LABEL[first.status] : undefined,
    };
  }

  // 2. Enforce RBAC ethical walls BEFORE answering restricted data
  const asksHrPrivate = matchesAny(q, [
    'salary',
    'salaries',
    'payroll',
    'compensation',
    'stipend',
    'hr policy',
    'hr-101',
    'hr101',
    'hr-102',
    'hr102',
    'bar',
    'cle',
    'leave',
    'pto',
    'onboarding compliance',
    'verification doc',
    'roster',
    'personnel',
  ]);

  const asksManagerOrTeam2 = matchesAny(q, [
    'team 2',
    't-201',
    't201',
    't-202',
    't202',
    't-203',
    't203',
    't-204',
    't204',
    'retainer',
    'wip',
    'realization',
    'term sheet',
    'sha',
    'fema',
    'series c',
    'cci',
    'merger clearance',
    'garuda',
    'indus bio',
    'partner',
    'billing',
    'sign-off',
    'workload',
    'executive',
  ]);

  if (role === 'intern' && (asksHrPrivate || asksManagerOrTeam2)) {
    const body = asksHrPrivate
      ? 'Sorry, I cannot share HR personnel records, Bar/CLE audits, compensation, or policy administration under Intern access. Use HR Support in the top-left menu for direct help from HR.'
      : 'Sorry, I cannot open that one under Intern access. Your clearance is strictly scoped to Task Team 1 assignments, while Task Team 2 matters, retainers, and management financials require Manager clearance.';
    return {
      title: 'Access Restricted',
      badge: 'Intern Clearance · Task Team 1 Only',
      restricted: true,
      body,
      spoken: body,
      meta: 'Policy ENF-01 · Ethical Wall & Role-Scoped Access',
    };
  }

  if (role === 'hr' && asksManagerOrTeam2 && !matchesAny(q, ['onboarding', 'roster', 'compliance', 'bar', 'cle'])) {
    const body = 'Sorry, I cannot open client matter work product, Team 2 deals, or WIP financials under HR access. Those require Manager clearance.';
    return {
      title: 'Access Restricted',
      badge: 'HR Clearance · Personnel & Policies',
      restricted: true,
      body,
      spoken: body,
      meta: 'Policy ENF-02 · Ethical Wall & Role-Scoped Access',
    };
  }

  // 3. Direct contact / office / currency questions
  if (matchesAny(q, ['hr phone', 'call hr', 'hr support', 'contact hr', 'hr number', 'phone number'])) {
    return {
      title: 'HR Support Desk',
      badge: 'Direct Contact · IST',
      body: 'You can reach the HR Support Line at +91 22 4000 0199 during core hours (9:30 AM to 6:30 PM IST), or click HR Support in the top-left menu to copy the number.',
      spoken: 'Sure! You can reach our HR Support Desk at plus nine one, two two, four zero zero zero, zero one nine nine, between 9:30 AM and 6:30 PM IST.',
      resources: ['HR Support Line: +91 22 4000 0199'],
    };
  }

  if (matchesAny(q, ['rupee', 'rupees', 'inr', 'usd', 'dollar', 'dollars', 'currency'])) {
    return {
      title: 'Billing Currency (INR & USD)',
      badge: 'Workspace Settings',
      body: 'Philco defaults to Indian Rupees (INR ₹) and lets you switch instantly to US Dollars (USD $) using the toggle in the dashboard top bar or in Settings. Amounts convert at ₹85 per USD.',
      spoken: 'Philco defaults to Indian Rupees, and you can switch to US Dollars anytime using the toggle in the top right of the dashboard.',
      meta: 'Exchange baseline: 1 USD = ₹85',
    };
  }

  if (matchesAny(q, ['office', 'offices', 'mumbai', 'bengaluru', 'bangalore', 'delhi', 'hyderabad', 'chennai', 'pune', 'location'])) {
    return {
      title: 'Connected India Offices',
      badge: 'India Practice',
      body: 'Philco connects teams across six India offices: Mumbai, Bengaluru, New Delhi, Hyderabad, Chennai, and Pune. Core collaboration hours run from 10:30 AM to 5:00 PM IST.',
      spoken: 'We have six connected offices across India: Mumbai, Bengaluru, New Delhi, Hyderabad, Chennai, and Pune. Core team hours run from 10:30 AM to 5 PM IST.',
    };
  }

  // 4. Match a specific cleared task + natural follow-up intent (reviewer / deadline / status / steps)
  const matchedTask = visible.find(
    (t) =>
      q.includes(t.id.toLowerCase()) ||
      q.includes(t.id.toLowerCase().replace('-', '')) ||
      (t.id === 'T-101' && matchesAny(q, ['workstation', 'sso', 'setup', 'mfa', 'conflict check setup'])) ||
      (t.id === 'T-102' && matchesAny(q, ['nda', 'confidential', 'ethical wall', 'filing'])) ||
      (t.id === 'T-103' && matchesAny(q, ['discovery', 'document review', 'brief', 'binder', 'm-04', 'vindhya', 'bombay'])) ||
      (t.id === 'T-104' && matchesAny(q, ['weekly', 'time & status', 'status log', 'friday', '0.1h'])) ||
      (t.id === 'T-105' && matchesAny(q, ['citation', 'case law', 'scc', 'manupatra', 'deccan'])) ||
      (t.id === 'T-106' && matchesAny(q, ['closing binder', 'closing bible', 'narmada', 'roc', 'signature packet'])) ||
      (t.id === 'HR-101' && matchesAny(q, ['bar', 'cle', 'sanad', 'aor', 'standing'])) ||
      (t.id === 'HR-102' && matchesAny(q, ['cohort', 'conflict sign-off'])) ||
      (t.id === 'T-201' && matchesAny(q, ['wip', 'retainer', 'utilization'])) ||
      (t.id === 'T-202' && matchesAny(q, ['term sheet', 'sha', 'fema', 'indus bio', 'redline'])) ||
      (t.id === 'T-203' && matchesAny(q, ['cci', 'merger clearance', 'regulatory', 'form i'])) ||
      (t.id === 'T-204' && matchesAny(q, ['garuda', 'section 9', 'delhi hc', 'motion response']))
  );

  if (matchedTask) {
    const statusLabel = TASK_STATUS_LABEL[matchedTask.status] ?? matchedTask.status;

    if (matchesAny(q, ['who', 'reviewer', 'send to', 'submit to', 'contact for'])) {
      return {
        title: `${matchedTask.id} Reviewer`,
        badge: `${matchedTask.team} · ${matchedTask.matter}`,
        body: `You'll want to send ${matchedTask.id} (${matchedTask.title}) to ${matchedTask.reviewer} once it's ready. Current status is ${statusLabel}, and it's due ${matchedTask.due}.`,
        spoken: `For ${matchedTask.title}, your reviewer is ${matchedTask.reviewer}. It's currently marked ${statusLabel} and due ${matchedTask.due}.`,
        resources: matchedTask.resources,
        meta: `Status: ${statusLabel} · Due: ${matchedTask.due}`,
        taskId: matchedTask.id,
        taskStatus: matchedTask.status,
        taskStatusLabel: statusLabel,
      };
    }

    if (matchesAny(q, ['when', 'due', 'deadline', 'time left'])) {
      return {
        title: `${matchedTask.id} Deadline`,
        badge: `${matchedTask.team} · ${matchedTask.matter}`,
        body: `${matchedTask.title} is due ${matchedTask.due}. Right now it's marked as ${statusLabel} (${matchedTask.hoursLogged.toFixed(1)} hours logged). Reviewer: ${matchedTask.reviewer}.`,
        spoken: `${matchedTask.title} is due ${matchedTask.due}. Right now it's ${statusLabel} with ${matchedTask.hoursLogged.toFixed(1)} hours logged. Let me know if you want the checklist!`,
        resources: matchedTask.resources,
        meta: `Status: ${statusLabel} · Reviewer: ${matchedTask.reviewer}`,
        taskId: matchedTask.id,
        taskStatus: matchedTask.status,
        taskStatusLabel: statusLabel,
      };
    }

    return {
      title: `${matchedTask.id}: ${matchedTask.title}`,
      badge: `${matchedTask.team} · ${matchedTask.matter}`,
      body: matchedTask.summary,
      spoken: `Sure thing! For ${matchedTask.title}, it's currently ${statusLabel} and due ${matchedTask.due}. ${matchedTask.summary} Here are the first steps: ${matchedTask.steps.slice(0, 2).join('. Next, ')}.`,
      bullets: matchedTask.steps,
      resources: matchedTask.resources,
      meta: `Status: ${statusLabel} · Due: ${matchedTask.due} · Reviewer: ${matchedTask.reviewer}`,
      taskId: matchedTask.id,
      taskStatus: matchedTask.status,
      taskStatusLabel: statusLabel,
    };
  }

  // 5. Task counts, progress, blockers, and lists
  if (matchesAny(q, ['task table', 'tasks', 'what do i have', 'progress', 'blocker', 'to do', 'todo', 'list', 'status', 'how many', 'left', 'done', 'completed'])) {
    const open = visible.filter((t) => t.status !== 'filed');
    const done = visible.filter((t) => t.status === 'filed');
    return {
      title:
        role === 'manager'
          ? 'All Practice Tasks (Team 1, Team 2 & HR)'
          : role === 'hr'
            ? 'HR & Onboarding Task Queue'
            : 'Task Team 1: Active Assignments',
      badge: `${ROLE_META[role].label} · ${open.length} Open · ${done.length} Done`,
      body: `You have ${visible.length} total tasks visible (${open.length} open, ${done.length} completed). Click any task above or ask me about one by name or ID for the full checklist:`,
      spoken: `You have ${open.length} open ${open.length === 1 ? 'task' : 'tasks'} and ${done.length} completed right now. ${open[0] ? `The top open one is ${open[0].title}, due ${open[0].due}.` : ''}`,
      bullets: visible.map(
        (t) => `${t.id} (${t.matter}): ${t.title} [${TASK_STATUS_LABEL[t.status]} · Due ${t.due}]`
      ),
      meta: 'Live status synced with the Task Table.',
    };
  }

  // 6. Handbook articles scoped cleanly to role
  const scopedHandbook = (LAW_FIRM_DATASET.handbook ?? []).filter((h) => h.scope.includes(role));
  const matchedHandbook = scopedHandbook.find(
    (h) =>
      (h.id === 'HB-01' && matchesAny(q, ['workstation', 'sso', 'mfa', 'conflict intake'])) ||
      (h.id === 'HB-02' && matchesAny(q, ['ethical wall', 'dpdpa', 'clean desk', 'privacy'])) ||
      (h.id === 'HB-03' && matchesAny(q, ['template', 'm-04', 'memo', 'citation', 'scc'])) ||
      (h.id === 'HB-04' && matchesAny(q, ['0.1', 'timesheet', 'time entry', 'cutoff', 'narrative'])) ||
      (h.id === 'HB-05' && matchesAny(q, ['office hours', 'core hours', 'leave policy']))
  );
  if (matchedHandbook) {
    return {
      title: matchedHandbook.title,
      badge: `Handbook · ${matchedHandbook.category}`,
      body: matchedHandbook.summary,
      spoken: `Here's what the handbook says about ${matchedHandbook.title}: ${matchedHandbook.summary}`,
      bullets: matchedHandbook.steps,
      resources: ['Practice Handbook'],
      meta: `Estimated read: ${matchedHandbook.readTime}`,
    };
  }

  // 7. FAQs lookup
  const matchedFaq = (LAW_FIRM_DATASET.faqs ?? []).find((f) => {
    const fq = f.q.toLowerCase();
    return (
      (fq.includes('task team 1') && matchesAny(q, ['why can an intern', 'only see team 1', 'why only task team'])) ||
      (fq.includes('without pinging') && matchesAny(q, ['without pinging', 'without asking hr', 'without asking manager']))
    );
  });
  if (matchedFaq) {
    return {
      title: matchedFaq.q,
      badge: 'Philco FAQ',
      body: matchedFaq.a,
      spoken: matchedFaq.a,
      resources: ['Practice Handbook'],
    };
  }

  // 8. HR & Manager private HR policies
  if ((role === 'hr' || role === 'manager') && asksHrPrivate) {
    if (matchesAny(q, ['leave', 'pto', 'hours'])) {
      return {
        title: 'Standard IST Hours & Leave Policy',
        badge: 'HR Policy · India Practice',
        body: 'Core practice hours are 9:30 AM to 6:30 PM IST across Mumbai, Bengaluru, New Delhi, and Hyderabad desks. Planned leave requests require 5 business days notice via the HR Portal.',
        spoken: 'Core practice hours run from 9:30 AM to 6:30 PM IST, with a main collaboration window from 10:30 to 5. Planned leave needs 5 business days notice in the HR portal.',
        bullets: [
          'Core collaboration window: 10:30 AM to 5:00 PM IST.',
          'Emergency or sick leave: notify HR Desk before 9:30 AM IST.',
          'Weekly time-entry cutoff: Friday 3:00 PM IST.',
        ],
        resources: ['Practice Handbook Sec. 4.2', 'HR Support Line: +91 22 4000 0199'],
        meta: 'Policy Revision 2026.5-IN · Cleared for HR & Management',
      };
    }
    if (matchesAny(q, ['verification', 'document', 'day-1', 'roster'])) {
      return {
        title: 'Onboarding Verification & Cohort Roster',
        badge: 'HR Records · Fall 2026 India Cohort',
        body: 'All incoming cohorts require university ID, PAN/Aadhaar KYC verification, signed NDA-2026, and conflict-check clearance within 24 hours of start.',
        spoken: 'For incoming cohorts, everyone needs their university ID, PAN or Aadhaar KYC check, signed NDA 2026, and conflict clearance within 24 hours of starting.',
        bullets: [
          'Task Team 1 Cohort: 4 active interns (Mumbai, Bengaluru, New Delhi, Chennai).',
          'T-101 Workstation & Conflict Setup: 4/4 verified.',
          'T-102 NDA-2026 Filing: 3/4 countersigned, 1 in review.',
        ],
        resources: ['Compliance Vault -> /hr/onboarding-2026', 'Verification Checklist (HR-09)'],
        meta: 'Updated today · Cleared for HR & Management',
      };
    }
    return {
      title: 'Bar Council, CLE & Onboarding Summary',
      badge: 'HR Scope · Live Status',
      body: 'Overall India firm compliance is at 92%. One Task Team 1 NDA-2026 packet is in review, and two associates have upcoming State Bar renewal uploads.',
      spoken: 'Right now firm compliance is at 92 percent. One NDA packet is still in review, and two associates have upcoming State Bar renewals.',
      bullets: [
        'HR-101: Bar Council Enrollment & AOR Audit (In Review · Due Oct 30 IST).',
        'HR-102: Cohort Onboarding & Conflict Sign-Off (Approved).',
      ],
      resources: ['HR Compliance Ledger', 'HR Support Line: +91 22 4000 0199'],
      meta: 'Cleared for HR & Management',
    };
  }

  // 9. Manager-only Matters & Clients natural lookups
  if (role === 'manager') {
    const matchedMatter = LAW_FIRM_DATASET.matters.find(
      (m) => q.includes(m.id.toLowerCase()) || q.includes(m.name.toLowerCase()) || q.includes(m.clientName.toLowerCase())
    );
    if (matchedMatter) {
      return {
        title: `${matchedMatter.id}: ${matchedMatter.name}`,
        badge: `${matchedMatter.practice} · ${matchedMatter.office}`,
        body: `Client: ${matchedMatter.clientName}. Lead: ${matchedMatter.lead}. Status: ${matchedMatter.status}. Recorded WIP is ${formatMoneyAmount(matchedMatter.wipUsd, 'INR', true)} against an authorized cap of ${formatMoneyAmount(matchedMatter.budgetCapUsd, 'INR', true)}.`,
        spoken: `${matchedMatter.name} for ${matchedMatter.clientName} is led by ${matchedMatter.lead} in ${matchedMatter.office}. It's currently ${matchedMatter.status}, with ${formatMoneyAmount(matchedMatter.wipUsd, 'INR', true)} recorded WIP.`,
        resources: ['Matters'],
        meta: `Opened: ${matchedMatter.openDate}`,
      };
    }

    if (matchesAny(q, ['matter', 'matters', 'client', 'clients'])) {
      return {
        title: 'Active Matters & Client Portfolio',
        badge: 'Manager · Full Clearance',
        body: `You have ${LAW_FIRM_DATASET.matters.length} active matters across ${LAW_FIRM_DATASET.clients.length} client accounts in India.`,
        spoken: `You have ${LAW_FIRM_DATASET.matters.length} active matters across ${LAW_FIRM_DATASET.clients.length} client accounts right now. Want me to open the Matters tab?`,
        bullets: LAW_FIRM_DATASET.matters.slice(0, 4).map((m) => `${m.id} (${m.clientName}): ${m.name} [${m.status}]`),
        resources: ['Matters', 'Clients'],
      };
    }

    if (asksManagerOrTeam2) {
      return {
        title: 'Practice Operations & Partner Sign-Off Brief',
        badge: 'Manager · Full Clearance',
        body: 'Billable pipeline is ahead of plan across Litigation and Corporate. Four items across Task Team 1 and Task Team 2 require partner/manager review this week.',
        spoken: 'Good news, the billable pipeline is ahead of plan! There are four items needing review this week, including T-201 WIP Audit and T-202 Indus Bio redline.',
        bullets: [
          'T-201 (Task Team 2): Q4 Strategic Account & WIP Audit (In Progress · Due Friday 6 PM IST).',
          'T-202 (Indus Bio #602): Series C SHA & FEMA Pricing Redline (In Review · Due Tomorrow 2 PM IST).',
          'T-103 (Vindhya v. Apex · Bombay HC): Discovery Review Brief (Associate review pending).',
          'HR-101: Bar Council Enrollment & AOR Audit (Final sign-off due Oct 30).',
        ],
        resources: ['Partner WIP Ledger', 'Master Task Queue'],
        meta: 'Full Organization Clearance',
      };
    }
  }

  // 10. Honest, friendly fallback (no fake hallucinated facts)
  return {
    title: `Philco (${ROLE_META[role].label} View)`,
    badge: ROLE_META[role].clearanceLabel,
    body:
      role === 'intern'
        ? "I'm currently connected to your Task Team 1 records and handbook guides. Try asking me about T-101 through T-106, who reviews a task, deadlines, templates, or office hours."
        : role === 'hr'
          ? "I'm currently connected to HR tasks, onboarding checklists, Bar/CLE audits, and leave policies. Ask me about any of those and I'll pull it right up."
          : "I'm currently connected to all workspace tasks, matters, clients, HR compliance, and handbook records. Ask me about any of them! (For open-ended questions outside firm data, your backend team can plug in a live AI model.)",
    spoken:
      "I'm your office mate connected to your workspace tasks, deadlines, and handbook right now. Try asking me about a task, a deadline, or who reviews your work!",
    bullets: ROLE_META[role].suggestedPrompts,
    meta: 'Tip: ask by Task ID, reviewer, deadline, or handbook topic.',
  };
}
