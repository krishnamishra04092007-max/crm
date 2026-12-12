export type Role = "intern" | "analyst" | "manager";

export interface SessionUser {
  role: Role;
  operator_id: string;
  expires_at: number;
  allowed_doc_types: string[];
  allowed_schema_relations: string[];
}

export interface Pipeline {
  id: number;
  name: string;
  is_default: number;
  rotting_days: number;
  created_at: string;
}

export interface PipelineStage {
  id: number;
  pipeline_id: number;
  name: string;
  code: string;
  probability: number;
  sort_order: number;
  color: string;
  is_won: number;
  is_lost: number;
}

export interface Account {
  id: number;
  name: string;
  industry: string;
  website: string;
  phone: string;
  city: string;
  country: string;
  annual_revenue: number;
  employees: number;
  owner_name: string;
  created_at: string;
}

export interface Contact {
  id: number;
  first_name: string;
  last_name: string;
  email: string;
  phone: string;
  job_title: string;
  account_id: number | null;
  account_name?: string;
  lead_source: string;
  city: string;
  owner_name: string;
  created_at: string;
}

export interface Lead {
  id: number;
  title: string;
  first_name: string;
  last_name: string;
  email: string;
  phone: string;
  company: string;
  job_title: string;
  source: string;
  status: "New" | "Contacted" | "Qualified" | "Unqualified" | "Converted";
  score: number;
  estimated_value: number;
  owner_name: string;
  notes: string;
  converted_deal_id: number | null;
  created_at: string;
  updated_at: string;
}

export interface Deal {
  id: number;
  title: string;
  pipeline_id: number;
  stage_id: number;
  stage_name?: string;
  stage_color?: string;
  stage_probability?: number;
  stage_is_won?: number;
  stage_is_lost?: number;
  pipeline_rotting_days?: number;
  value: number;
  currency: string;
  probability: number;
  expected_close_date: string;
  lead_source: string;
  contact_id: number | null;
  contact_name?: string;
  contact_email?: string;
  account_id: number | null;
  account_name?: string;
  owner_name: string;
  description: string;
  lost_reason: string;
  custom_fields: string;
  stage_entered_at: string;
  created_at: string;
  updated_at: string;
}

export interface Activity {
  id: number;
  type: "Call" | "Meeting" | "Task" | "Email" | "Note" | "StageChange";
  title: string;
  description: string;
  due_at: string | null;
  is_done: number;
  priority: "Low" | "Medium" | "High";
  deal_id: number | null;
  deal_title?: string;
  lead_id: number | null;
  contact_id: number | null;
  contact_name?: string;
  account_id: number | null;
  owner_name: string;
  created_at: string;
}

export interface Product {
  id: number;
  sku: string;
  name: string;
  category: string;
  brand?: string;
  price_tier?: string;
  unit_cost?: number | null;
  unit_price: number;
  description: string;
  in_stock: number;
  created_at: string;
}

export interface QuoteItem {
  id?: number;
  quote_id?: number;
  product_id: number | null;
  name: string;
  quantity: number;
  unit_price: number;
  discount_pct: number;
  total: number;
}

export interface Quote {
  id: number;
  quote_number: string;
  subject: string;
  deal_id: number | null;
  deal_title?: string;
  contact_id: number | null;
  contact_name?: string;
  account_id: number | null;
  account_name?: string;
  status: "Draft" | "Sent" | "Accepted" | "Rejected";
  valid_until: string;
  subtotal: number;
  discount_amount: number;
  tax_amount: number;
  grand_total: number;
  notes: string;
  items?: QuoteItem[];
  created_at: string;
}

export interface CustomAttribute {
  id: number;
  entity_type: "deal" | "lead" | "contact" | "account";
  code: string;
  label: string;
  field_type: "text" | "number" | "select" | "date";
  options_json: string;
  is_required: number;
  sort_order: number;
}

export interface AuditLogEntry {
  audit_id: number;
  event_ts: string;
  actor_role: Role;
  action: string;
  resource: string;
  decision: "ALLOW" | "DENY";
  reason: string;
  request_detail: string | null;
  result_count: number;
}
