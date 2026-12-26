import {
  AUTH_SYNC_EVENT,
  PHILCO_AUDIT_EVENT,
  type AuthAccount,
  type CopilotResponse,
  type PhilcoAuditEntry,
  type TaskItem,
  type TaskStatus,
  type UserRole,
} from '@/data/philcoTypes';
import { ApiError, apiRequest, apiRequestWithMeta } from './http';

export interface LoginPayload {
  email: string;
  password: string;
  captchaToken?: string;
}

export interface LoginResult {
  user: AuthAccount;
}

export interface CreateUserPayload {
  creatorRole: UserRole;
  email: string;
  roleLabel: string;
  displayName?: string;
  password: string;
  starterTeam?: string;
}

export interface ChangePasswordPayload {
  email?: string;
  currentPassword: string;
  newPassword: string;
}

export interface AskCopilotPayload {
  query: string;
  role: UserRole;
  liveTasks?: TaskItem[];
  userName?: string;
}

export interface TasksPageQuery {
  limit?: number;
  offset?: number;
  team?: string;
  status?: string;
  q?: string;
}

export interface TasksPageResult {
  items: TaskItem[];
  total: number;
}

export interface WorkspaceMetadata {
  name?: string;
  version?: string;
  asOf?: string;
  usdToInrRate?: number;
  totals?: {
    clients?: number;
    matters?: number;
    messages?: number;
    tasks?: number;
  };
  benchmarks?: {
    firmUtilizationRate: number;
    industryUtilizationRate: number;
    dailyBillableHoursAvg: number;
    realizationRate: number;
    collectionRate: number;
    effectiveCaptureRate: number;
    avgLockupDays: number;
  };
  sources?: string[];
}

export interface WorkspacePracticeArea {
  id: string;
  name: string;
  description?: string;
  billingModel: string;
  headcount: number;
  monthlyTargetHours: number;
}

export interface WorkspaceBillingRate {
  id: string;
  practiceAreaId?: string;
  practice?: string;
  seniority: string;
  roleTitle: string;
  hourlyRateUsd: number;
  hourlyRateInr?: number;
}

export interface WorkspaceClient {
  id: string;
  name: string;
  industry: string;
  leadPartner: string;
  office: string;
  status: string;
  retainerUsd?: number;
  billedYtdUsd?: number;
}

export interface WorkspaceMatter {
  id: string;
  clientId: string;
  clientName: string;
  practiceAreaId?: string;
  practice?: string;
  name: string;
  lead: string;
  office: string;
  openDate: string;
  status: string;
  budgetCapUsd: number;
  wipUsd: number;
}

export interface WorkspaceMessage {
  id: string;
  sender: string;
  roleTitle: string;
  subject: string;
  channel: string;
  sentAt?: string;
  agoMinutes?: number;
  unread: boolean;
  scope?: string[];
  thread: { from: string; text: string; time: string }[];
  taskId?: string | null;
}

export interface WorkspaceHandbookEntry {
  id: string;
  category: string;
  title: string;
  summary: string;
  readTime: string | number;
  scope?: string[];
  steps: string[];
}

export interface WorkspaceFaq {
  id?: string | number;
  q: string;
  a: string;
}

export interface PhilcoWorkspaceData {
  metadata: WorkspaceMetadata;
  practice_areas: WorkspacePracticeArea[];
  billing_rates: WorkspaceBillingRate[];
  clients: WorkspaceClient[];
  matters: WorkspaceMatter[];
  messages: WorkspaceMessage[];
  handbook: WorkspaceHandbookEntry[];
  faqs: WorkspaceFaq[];
}

export interface BillingSummaryMonth {
  month: string;
  invoice_count: number;
  billed_hours: number;
  billed_usd: number;
  paid_usd: number;
  outstanding_usd: number;
}

export interface BillingSummaryResponse {
  months: BillingSummaryMonth[];
}

export interface PhilcoApi {
  getMe(): Promise<LoginResult | null>;
  login(payload: LoginPayload): Promise<LoginResult>;
  logout(): Promise<void>;
  changePassword(payload: ChangePasswordPayload): Promise<{ error?: string; account?: AuthAccount }>;

  listAccounts(): Promise<AuthAccount[]>;
  createUser(payload: CreateUserPayload): Promise<{ error?: string; account?: AuthAccount }>;
  revokeUser(creatorRole: UserRole, email: string): Promise<void>;

  listTasks(role: UserRole, query?: TasksPageQuery): Promise<TaskItem[]>;
  listTasksPage(role: UserRole, query?: TasksPageQuery): Promise<TasksPageResult>;
  updateTaskStatus(taskId: string, status: TaskStatus): Promise<{ id: string; status: TaskStatus }>;

  getWorkspaceData(role: UserRole): Promise<PhilcoWorkspaceData>;
  getBillingSummary(): Promise<BillingSummaryResponse>;

  askCopilot(payload: AskCopilotPayload): Promise<CopilotResponse>;

  getAuditLog(): Promise<PhilcoAuditEntry[]>;
  logInteraction(entry: Omit<PhilcoAuditEntry, 'id' | 'timestamp'>): Promise<PhilcoAuditEntry>;
  clearAuditLog(): Promise<void>;
}

async function loadMockKnowledge() {
  if (import.meta.env.VITE_DATA_MODE === 'api') {
    throw new Error('Mock dataset is disabled in API mode.');
  }
  return import('@/data/philcoKnowledge');
}

function createMockPhilcoApi(): PhilcoApi {
  return {
    async getMe() {
      return null;
    },

    async login({ email, password }) {
      const mod = await loadMockKnowledge();
      const matched = mod.authenticateUser(email, password);
      if (!matched) {
        throw new Error('Invalid work email or password.');
      }
      return { user: matched };
    },

    async logout() {
      return;
    },

    async changePassword(payload) {
      const mod = await loadMockKnowledge();
      return mod.updateUserPassword({
        email: payload.email ?? '',
        currentPassword: payload.currentPassword,
        newPassword: payload.newPassword,
      });
    },

    async listAccounts() {
      const mod = await loadMockKnowledge();
      return mod.getAllAccounts();
    },

    async createUser(payload) {
      const mod = await loadMockKnowledge();
      return mod.createUserByHr(payload);
    },

    async revokeUser(creatorRole, email) {
      const mod = await loadMockKnowledge();
      mod.revokeAccountByHr(creatorRole, email);
    },

    async listTasks(role) {
      const mod = await loadMockKnowledge();
      return mod.getVisibleTasks(role, mod.TASK_TABLE);
    },

    async listTasksPage(role, query) {
      const mod = await loadMockKnowledge();
      const all = mod.getVisibleTasks(role, mod.TASK_TABLE);
      const offset = query?.offset ?? 0;
      const limit = query?.limit ?? 50;
      return {
        items: all.slice(offset, offset + limit),
        total: all.length,
      };
    },

    async updateTaskStatus(taskId, status) {
      return { id: taskId, status };
    },

    async getWorkspaceData(role) {
      const mod = await loadMockKnowledge();
      const ds = mod.LAW_FIRM_DATASET;
      return {
        metadata: ds.metadata,
        practice_areas: role === 'manager' ? ds.practice_areas : [],
        billing_rates: role === 'manager' ? ds.billing_rates : [],
        clients: role === 'intern' ? [] : ds.clients,
        matters: role === 'manager' ? ds.matters : [],
        messages: ds.messages.filter((m) => m.scope.includes(role)),
        handbook: ds.handbook.filter((h) => h.scope.includes(role)),
        faqs: ds.faqs,
      };
    },

    async getBillingSummary() {
      return { months: [] };
    },

    async askCopilot({ query, role, liveTasks, userName }) {
      const mod = await loadMockKnowledge();
      return mod.queryPhilco(query, role, liveTasks ?? mod.TASK_TABLE, userName);
    },

    async getAuditLog() {
      const mod = await loadMockKnowledge();
      return mod.getAuditLog();
    },

    async logInteraction(entry) {
      const mod = await loadMockKnowledge();
      return mod.logPhilcoInteraction(entry);
    },

    async clearAuditLog() {
      const mod = await loadMockKnowledge();
      mod.clearAuditLog();
    },
  };
}

function notifyEvent(name: string) {
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new Event(name));
  }
}

const httpPhilcoApi: PhilcoApi = {
  async getMe() {
    try {
      return await apiRequest<LoginResult>('/auth/me', { skipUnauthorizedEvent: true });
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        return null;
      }
      throw err;
    }
  },

  async login(payload) {
    return apiRequest<LoginResult>('/auth/login', {
      method: 'POST',
      body: payload,
    });
  },

  async logout() {
    await apiRequest<void>('/auth/logout', { method: 'POST' });
  },

  async changePassword(payload) {
    return apiRequest<{ error?: string; account?: AuthAccount }>('/auth/password', {
      method: 'POST',
      body: {
        currentPassword: payload.currentPassword,
        newPassword: payload.newPassword,
      },
    });
  },

  async listAccounts() {
    return apiRequest<AuthAccount[]>('/users');
  },

  async createUser(payload) {
    const res = await apiRequest<{ error?: string; account?: AuthAccount }>('/users', {
      method: 'POST',
      body: {
        email: payload.email,
        roleLabel: payload.roleLabel,
        displayName: payload.displayName,
        password: payload.password,
        starterTeam: payload.starterTeam,
      },
    });
    notifyEvent(AUTH_SYNC_EVENT);
    return res;
  },

  async revokeUser(_creatorRole, email) {
    await apiRequest<void>(`/users/${encodeURIComponent(email)}`, { method: 'DELETE' });
    notifyEvent(AUTH_SYNC_EVENT);
  },

  async listTasks(role, query) {
    const page = await this.listTasksPage(role, query);
    return page.items;
  },

  async listTasksPage(_role, query) {
    const params = new URLSearchParams();
    if (query?.limit !== undefined) params.set('limit', String(query.limit));
    if (query?.offset !== undefined) params.set('offset', String(query.offset));
    if (query?.team) params.set('team', query.team);
    if (query?.status) params.set('status', query.status);
    if (query?.q) params.set('q', query.q);
    const qs = params.toString();
    const { data, headers } = await apiRequestWithMeta<TaskItem[]>(`/tasks${qs ? `?${qs}` : ''}`);
    const totalHeader = headers.get('X-Total-Count');
    const total = totalHeader !== null ? Number(totalHeader) : data.length;
    return {
      items: data,
      total: Number.isFinite(total) ? total : data.length,
    };
  },

  async updateTaskStatus(taskId, status) {
    return apiRequest<{ id: string; status: TaskStatus }>(
      `/tasks/${encodeURIComponent(taskId)}/status`,
      {
        method: 'PATCH',
        body: { status },
      }
    );
  },

  async getWorkspaceData(_role) {
    return apiRequest<PhilcoWorkspaceData>('/workspace');
  },

  async getBillingSummary() {
    return apiRequest<BillingSummaryResponse>('/billing/summary');
  },

  async askCopilot({ query }) {
    return apiRequest<CopilotResponse>('/copilot/query', {
      method: 'POST',
      body: { query },
    });
  },

  async getAuditLog() {
    return apiRequest<PhilcoAuditEntry[]>('/audit');
  },

  async logInteraction(entry) {
    notifyEvent(PHILCO_AUDIT_EVENT);
    return {
      ...entry,
      id: `noop-${Date.now()}`,
      timestamp: Date.now(),
    };
  },

  async clearAuditLog() {
    throw new Error('Audit log is append-only');
  },
};

export const philcoApi: PhilcoApi =
  import.meta.env.VITE_DATA_MODE === 'api'
    ? httpPhilcoApi
    : createMockPhilcoApi();
