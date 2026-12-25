import type { Role } from "./types";

export type { Role };

export const ROLES: readonly Role[] = ["intern", "hr", "manager"] as const;

export interface RoleProfile {
  role: Role;
  title: string;
  short_badge: string;
  summary: string;
  allowed_resources: string[];
  denied_resources: string[];
  display_id: string;
  avatar_initials: string;
}

export const ROLE_PROFILES: Record<Role, RoleProfile> = {
  intern: {
    role: "intern",
    title: "Intern (Task Team 1 & Shared Knowledge)",
    short_badge: "Task Team 1 tasks, passages & shared FAQs",
    summary:
      "View Task Team 1 tasks, linked passages, intern-visible messages and handbook entries, and shared FAQs. No access to HR Operations, financial tables, client retainers, or audit logs.",
    allowed_resources: [
      "philco.tasks (Task Team 1)",
      "philco.passage (Task Team 1)",
      "philco.messages (intern-visible)",
      "philco.handbook (intern-visible)",
      "philco.faqs (shared)",
    ],
    denied_resources: [
      "philco.clients & philco.matters",
      "philco.invoices, philco.billing_rates & philco.practice_areas",
      "HR Operations tasks",
      "audit_logs",
    ],
    display_id: "intern@philco.local",
    avatar_initials: "IN",
  },
  hr: {
    role: "hr",
    title: "HR Operations (People, Onboarding & Client Directory)",
    short_badge: "HR Operations tasks, handbook & non-financial client directory",
    summary:
      "View HR Operations and HR-visible tasks, linked passages, HR messages, handbook, FAQs, and non-financial client metadata (id, name, industry, lead_partner, office, status).",
    allowed_resources: [
      "philco.tasks (HR Operations & hr-visible)",
      "philco.passage (HR-visible tasks)",
      "philco.messages (hr-visible)",
      "philco.handbook (hr-visible)",
      "philco.faqs (shared)",
      "philco.clients (non-financial columns only)",
    ],
    denied_resources: [
      "philco.clients (retainer_usd, billed_ytd_usd)",
      "philco.invoices, philco.billing_rates & philco.practice_areas",
      "philco.matters",
      "audit_logs",
    ],
    display_id: "hr@philco.local",
    avatar_initials: "HR",
  },
  manager: {
    role: "manager",
    title: "Manager (Full Firm, Financial & Matter Access)",
    short_badge: "Full access: all 9 Philco tables, passages, financials & audit_logs",
    summary:
      "Full read/write access across all Philco practice areas, billing rates, clients, matters, tasks, messages, handbook, FAQs, invoices, passages, and RBAC audit_logs.",
    allowed_resources: [
      "philco.practice_areas & philco.billing_rates",
      "philco.clients & philco.matters (including retainers & WIP)",
      "philco.invoices (all billing & payment records)",
      "philco.tasks, philco.messages, philco.handbook, philco.faqs",
      "philco.passage & philco.embedding",
      "audit_logs",
    ],
    denied_resources: [],
    display_id: "manager@philco.local",
    avatar_initials: "MG",
  },
};
