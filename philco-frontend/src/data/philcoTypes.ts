export type UserRole = 'manager' | 'hr' | 'intern';

export interface AuthAccount {
  email: string;
  password?: string;
  role: UserRole;
  displayName: string;
  title: string;
  team?: string;
}

export const AUTH_SYNC_EVENT = 'philco-auth-updated';
export const PHILCO_AUDIT_EVENT = 'philco-audit-updated';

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
  matterId?: string | null;
  matter?: string;
  title: string;
  practice: PracticeChannel;
  status: TaskStatus;
  owner: string;
  assignee?: string | null;
  office: string;
  hue?: number;
  placedMinutesAgo?: number;
  hoursLogged: number;
  hourlyRateUsd?: number;
  due: string;
  summary: string;
  steps: string[];
  resources: string[];
  reviewer: string;
}

export type BillingCurrency = 'INR' | 'USD';
export const USD_TO_INR = 85;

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
  taskId?: string | null;
  action?: string;
  target?: string | null;
  outcome?: string;
}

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

export function mapResourceToView(resource: string, role: UserRole): string {
  const r = resource.toLowerCase();
  if (
    r.includes('handbook') ||
    r.includes('guide') ||
    r.includes('policy') ||
    r.includes('checklist') ||
    r.includes('template') ||
    r.includes('scc') ||
    r.includes('manupatra')
  ) {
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

export function getVisibleTasks(role: UserRole, source: TaskItem[]): TaskItem[] {
  if (role === 'manager') return source;
  if (role === 'hr') {
    return source.filter(
      (t) => t.team === 'HR Operations' || t.id === 'T-101' || t.id === 'T-102'
    );
  }
  return source.filter((t) => t.team === 'Task Team 1');
}
