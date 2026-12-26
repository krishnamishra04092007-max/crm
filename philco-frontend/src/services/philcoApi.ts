import {
  AUTH_SYNC_EVENT,
  LAW_FIRM_DATASET,
  PHILCO_AUDIT_EVENT,
  TASK_TABLE,
  authenticateUser,
  clearAuditLog as clearLocalAuditLog,
  createUserByHr,
  getAllAccounts,
  getAuditLog as getLocalAuditLog,
  getVisibleTasks,
  logPhilcoInteraction,
  queryPhilco,
  revokeAccountByHr,
  updateUserPassword,
  type AuthAccount,
  type CopilotResponse,
  type PhilcoAuditEntry,
  type TaskItem,
  type TaskStatus,
  type UserRole,
} from '@/data/philcoKnowledge';
import { IS_API_MODE } from './config';
import { apiRequest, setAuthToken } from './http';

export interface LoginPayload {
  email: string;
  password: string;
  captchaToken?: string;
}

export interface LoginResult {
  user: AuthAccount;
  token?: string;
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
  email: string;
  currentPassword: string;
  newPassword: string;
}

export interface AskCopilotPayload {
  query: string;
  role: UserRole;
  liveTasks?: TaskItem[];
  userName?: string;
}

export interface PhilcoWorkspaceData {
  metadata: typeof LAW_FIRM_DATASET.metadata;
  practice_areas: typeof LAW_FIRM_DATASET.practice_areas;
  billing_rates: typeof LAW_FIRM_DATASET.billing_rates;
  clients: typeof LAW_FIRM_DATASET.clients;
  matters: typeof LAW_FIRM_DATASET.matters;
  messages: typeof LAW_FIRM_DATASET.messages;
  handbook: typeof LAW_FIRM_DATASET.handbook;
  faqs: typeof LAW_FIRM_DATASET.faqs;
}

export interface PhilcoApi {
  login(payload: LoginPayload): Promise<LoginResult>;
  logout(): Promise<void>;
  changePassword(payload: ChangePasswordPayload): Promise<{ error?: string; account?: AuthAccount }>;

  listAccounts(): Promise<AuthAccount[]>;
  createUser(payload: CreateUserPayload): Promise<{ error?: string; account?: AuthAccount }>;
  revokeUser(creatorRole: UserRole, email: string): Promise<void>;

  listTasks(role: UserRole): Promise<TaskItem[]>;
  updateTaskStatus(taskId: string, status: TaskStatus): Promise<{ id: string; status: TaskStatus }>;

  getWorkspaceData(role: UserRole): Promise<PhilcoWorkspaceData>;

  askCopilot(payload: AskCopilotPayload): Promise<CopilotResponse>;

  getAuditLog(): Promise<PhilcoAuditEntry[]>;
  logInteraction(entry: Omit<PhilcoAuditEntry, 'id' | 'timestamp'>): Promise<PhilcoAuditEntry>;
  clearAuditLog(): Promise<void>;
}

const mockPhilcoApi: PhilcoApi = {
  async login({ email, password }) {
    const matched = authenticateUser(email, password);
    if (!matched) {
      throw new Error('Invalid work email or password.');
    }
    return { user: matched };
  },

  async logout() {
    setAuthToken(null);
  },

  async changePassword(payload) {
    return updateUserPassword(payload);
  },

  async listAccounts() {
    return getAllAccounts();
  },

  async createUser(payload) {
    return createUserByHr(payload);
  },

  async revokeUser(creatorRole, email) {
    revokeAccountByHr(creatorRole, email);
  },

  async listTasks(role) {
    return getVisibleTasks(role, TASK_TABLE);
  },

  async updateTaskStatus(taskId, status) {
    return { id: taskId, status };
  },

  async getWorkspaceData(role) {
    return {
      metadata: LAW_FIRM_DATASET.metadata,
      practice_areas: role === 'manager' ? LAW_FIRM_DATASET.practice_areas : [],
      billing_rates: role === 'manager' ? LAW_FIRM_DATASET.billing_rates : [],
      clients: role === 'intern' ? [] : LAW_FIRM_DATASET.clients,
      matters: role === 'manager' ? LAW_FIRM_DATASET.matters : [],
      messages: LAW_FIRM_DATASET.messages.filter((m) => m.scope.includes(role)),
      handbook: LAW_FIRM_DATASET.handbook.filter((h) => h.scope.includes(role)),
      faqs: LAW_FIRM_DATASET.faqs,
    };
  },

  async askCopilot({ query, role, liveTasks, userName }) {
    return queryPhilco(query, role, liveTasks ?? TASK_TABLE, userName);
  },

  async getAuditLog() {
    return getLocalAuditLog();
  },

  async logInteraction(entry) {
    return logPhilcoInteraction(entry);
  },

  async clearAuditLog() {
    clearLocalAuditLog();
  },
};

function notifyEvent(name: string) {
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new Event(name));
  }
}

const httpPhilcoApi: PhilcoApi = {
  async login(payload) {
    const res = await apiRequest<LoginResult>('/auth/login', {
      method: 'POST',
      body: payload,
    });
    if (res.token) setAuthToken(res.token);
    return res;
  },

  async logout() {
    try {
      await apiRequest<void>('/auth/logout', { method: 'POST' });
    } finally {
      setAuthToken(null);
    }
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
      body: payload,
    });
    notifyEvent(AUTH_SYNC_EVENT);
    return res;
  },

  async revokeUser(_creatorRole, email) {
    await apiRequest<void>(`/users/${encodeURIComponent(email)}`, { method: 'DELETE' });
    notifyEvent(AUTH_SYNC_EVENT);
  },

  async listTasks(_role) {
    return apiRequest<TaskItem[]>('/tasks');
  },

  async updateTaskStatus(taskId, status) {
    return apiRequest<{ id: string; status: TaskStatus }>(`/tasks/${encodeURIComponent(taskId)}/status`, {
      method: 'PATCH',
      body: { status },
    });
  },

  async getWorkspaceData(_role) {
    return apiRequest<PhilcoWorkspaceData>('/workspace');
  },

  async askCopilot({ query, liveTasks }) {
    return apiRequest<CopilotResponse>('/copilot/query', {
      method: 'POST',
      body: {
        query,
        taskIds: liveTasks?.map((t) => t.id),
      },
    });
  },

  async getAuditLog() {
    return apiRequest<PhilcoAuditEntry[]>('/audit');
  },

  async logInteraction(entry) {
    const saved = await apiRequest<PhilcoAuditEntry>('/audit', {
      method: 'POST',
      body: entry,
    });
    notifyEvent(PHILCO_AUDIT_EVENT);
    return saved;
  },

  async clearAuditLog() {
    await apiRequest<void>('/audit', { method: 'DELETE' });
    notifyEvent(PHILCO_AUDIT_EVENT);
  },
};

export const philcoApi: PhilcoApi = IS_API_MODE ? httpPhilcoApi : mockPhilcoApi;
