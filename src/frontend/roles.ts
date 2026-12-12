import type { Role } from "./types";

export type { Role };

export const ROLES: readonly Role[] = ["intern", "analyst", "manager"] as const;

export interface RoleProfile {
  role: Role;
  title: string;
  short_badge: string;
  summary: string;
  allowed_resources: string[];
  denied_resources: string[];
  display_id: string;
  demo_pin: string;
  avatar_initials: string;
}

export const ROLE_PROFILES: Record<Role, RoleProfile> = {
  intern: {
    role: "intern",
    title: "Intern (Catalog & Public Trend Viewer)",
    short_badge: "Public catalog, promos & non-sensitive trends",
    summary:
      "Public product catalog, promotions, product reviews (anonymized), and non-sensitive revenue/product trends (no unit_cost, margin, inventory, raw orders, or customer PII).",
    allowed_resources: [
      "categories",
      "products (public columns, no unit_cost)",
      "promotions",
      "product_reviews (no customer names)",
      "v_monthly_revenue_trend",
      "v_monthly_product_sales (no gross_profit)",
      "CRM Deals & Leads (PII masked)",
    ],
    denied_resources: [
      "customers (PII)",
      "payments",
      "product_price_history",
      "warehouses & inventory",
      "orders, order_items, v_sales_summary",
      "audit_logs",
    ],
    display_id: "intern_01@company.local",
    demo_pin: "INT-2026",
    avatar_initials: "IN",
  },
  analyst: {
    role: "analyst",
    title: "Analyst (Commercial & Operations Analyst)",
    short_badge: "Sales analytics, price history & warehouse stock",
    summary:
      "Everything in Intern plus commercial analytics, unit costs, gross margins, price history, warehouse inventory, order line-items, and aggregated customer segments (no raw customer PII, payments, or audit_logs).",
    allowed_resources: [
      "All Intern resources",
      "v_sales_summary (customer_id omitted)",
      "v_monthly_product_sales (full metrics)",
      "product_price_history",
      "warehouses & inventory",
      "orders & order_items (no customer_id)",
      "CRM Deals, Leads & Quotes (analytics)",
    ],
    denied_resources: [
      "customers (raw PII: emails, names, addresses)",
      "payments (raw transactions/settlements)",
      "audit_logs",
    ],
    display_id: "analyst_ops@company.local",
    demo_pin: "ANL-2026",
    avatar_initials: "AN",
  },
  manager: {
    role: "manager",
    title: "Manager (Full Business & CRM Manager)",
    short_badge: "Full access: all 12 tables, 3 views, PII & audit_logs",
    summary:
      "Full read/write access across all e-commerce tables, CRM pipelines, customers, payments, warehouses, inventory, RAG scopes, and RBAC audit_logs.",
    allowed_resources: [
      "All 12 E-Commerce tables (including customers, payments, audit_logs)",
      "All 3 analytical views (v_sales_summary, v_monthly_product_sales, v_monthly_revenue_trend)",
      "Full CRM Deals, Leads, Contacts, Accounts & Quotes",
      "All RAG vector & SQL scopes",
    ],
    denied_resources: [],
    display_id: "manager_lead@company.local",
    demo_pin: "MGR-2026",
    avatar_initials: "MG",
  },
};

export const DEMO_CREDENTIALS: Record<
  Role,
  { operator_ids: string[]; display_id: string; pin: string }
> = {
  intern: {
    operator_ids: ["intern_01@company.local", "intern_01", "intern"],
    display_id: "intern_01@company.local",
    pin: "INT-2026",
  },
  analyst: {
    operator_ids: ["analyst_ops@company.local", "analyst_ops", "analyst"],
    display_id: "analyst_ops@company.local",
    pin: "ANL-2026",
  },
  manager: {
    operator_ids: ["manager_lead@company.local", "manager_lead", "manager"],
    display_id: "manager_lead@company.local",
    pin: "MGR-2026",
  },
};
