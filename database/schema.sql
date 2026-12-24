-- =============================================================================
-- Sole Database Canonical Schema (CRM + E-Commerce + RBAC + RAG)
-- Active SQLite File: database/ecommerce_crm.sqlite
-- Synchronized with: backend/db/client.py
-- =============================================================================

PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

-- -----------------------------------------------------------------------------
-- 1. Structured E-Commerce Domain (ERP Foundation)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS ecom_categories (
  category_id INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE,
  slug TEXT NOT NULL UNIQUE,
  description TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS ecom_products (
  product_id INTEGER PRIMARY KEY,
  sku TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  category_id INTEGER NOT NULL REFERENCES ecom_categories(category_id),
  brand TEXT NOT NULL,
  unit_cost REAL NOT NULL,
  base_price REAL NOT NULL,
  price_tier TEXT NOT NULL CHECK (price_tier IN ('budget', 'mid_range', 'premium', 'luxury')),
  weight_kg REAL NOT NULL DEFAULT 0.5,
  is_active INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS ecom_price_history (
  price_history_id INTEGER PRIMARY KEY AUTOINCREMENT,
  product_id INTEGER NOT NULL REFERENCES ecom_products(product_id) ON DELETE CASCADE,
  unit_price REAL NOT NULL,
  effective_from TEXT NOT NULL,
  effective_to TEXT,
  reason TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ecom_warehouses (
  warehouse_id INTEGER PRIMARY KEY,
  code TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  region TEXT NOT NULL,
  country TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ecom_inventory (
  inventory_id INTEGER PRIMARY KEY AUTOINCREMENT,
  warehouse_id INTEGER NOT NULL REFERENCES ecom_warehouses(warehouse_id) ON DELETE CASCADE,
  product_id INTEGER NOT NULL REFERENCES ecom_products(product_id) ON DELETE CASCADE,
  stock_on_hand INTEGER NOT NULL,
  reorder_point INTEGER NOT NULL DEFAULT 25,
  updated_at TEXT NOT NULL DEFAULT (datetime('now')),
  UNIQUE (warehouse_id, product_id)
);

CREATE TABLE IF NOT EXISTS ecom_customers (
  customer_id INTEGER PRIMARY KEY,
  email TEXT NOT NULL UNIQUE,
  full_name TEXT NOT NULL,
  segment TEXT NOT NULL CHECK (segment IN ('consumer', 'smb', 'enterprise', 'vip')),
  acquisition_channel TEXT NOT NULL,
  city TEXT NOT NULL,
  state_region TEXT NOT NULL,
  country TEXT NOT NULL DEFAULT 'USA',
  signup_date TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS ecom_promotions (
  promotion_id INTEGER PRIMARY KEY,
  promo_code TEXT NOT NULL UNIQUE,
  campaign_name TEXT NOT NULL,
  discount_pct REAL NOT NULL,
  starts_at TEXT NOT NULL,
  ends_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ecom_orders (
  order_id INTEGER PRIMARY KEY,
  order_number TEXT NOT NULL UNIQUE,
  customer_id INTEGER NOT NULL REFERENCES ecom_customers(customer_id),
  warehouse_id INTEGER NOT NULL REFERENCES ecom_warehouses(warehouse_id),
  promotion_id INTEGER REFERENCES ecom_promotions(promotion_id),
  order_status TEXT NOT NULL CHECK (order_status IN ('completed', 'shipped', 'processing', 'cancelled', 'refunded')),
  sales_channel TEXT NOT NULL CHECK (sales_channel IN ('web', 'mobile_app', 'b2b_portal')),
  order_date TEXT NOT NULL,
  subtotal_amount REAL NOT NULL,
  discount_amount REAL NOT NULL DEFAULT 0,
  shipping_amount REAL NOT NULL DEFAULT 0,
  tax_amount REAL NOT NULL DEFAULT 0,
  total_amount REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS ecom_order_items (
  order_item_id INTEGER PRIMARY KEY AUTOINCREMENT,
  order_id INTEGER NOT NULL REFERENCES ecom_orders(order_id) ON DELETE CASCADE,
  product_id INTEGER NOT NULL REFERENCES ecom_products(product_id),
  quantity INTEGER NOT NULL,
  unit_price_at_sale REAL NOT NULL,
  unit_cost_at_sale REAL NOT NULL,
  item_discount REAL NOT NULL DEFAULT 0,
  line_total REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS ecom_payments (
  payment_id INTEGER PRIMARY KEY AUTOINCREMENT,
  order_id INTEGER NOT NULL UNIQUE REFERENCES ecom_orders(order_id) ON DELETE CASCADE,
  payment_method TEXT NOT NULL,
  payment_status TEXT NOT NULL,
  amount_paid REAL NOT NULL,
  paid_at TEXT
);

CREATE TABLE IF NOT EXISTS ecom_product_reviews (
  review_id INTEGER PRIMARY KEY AUTOINCREMENT,
  product_id INTEGER NOT NULL REFERENCES ecom_products(product_id) ON DELETE CASCADE,
  customer_id INTEGER NOT NULL REFERENCES ecom_customers(customer_id) ON DELETE CASCADE,
  order_id INTEGER NOT NULL REFERENCES ecom_orders(order_id) ON DELETE CASCADE,
  rating INTEGER NOT NULL,
  review_title TEXT NOT NULL,
  review_body TEXT DEFAULT '',
  reviewed_at TEXT NOT NULL
);

-- -----------------------------------------------------------------------------
-- 2. Base-1 Security Governance & Grounded RAG Corpus
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS audit_logs (
  audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
  event_ts TEXT NOT NULL DEFAULT (datetime('now')),
  actor_role TEXT NOT NULL CHECK (actor_role IN ('intern', 'analyst', 'manager')),
  action TEXT NOT NULL,
  resource TEXT NOT NULL,
  decision TEXT NOT NULL CHECK (decision IN ('ALLOW', 'DENY')),
  reason TEXT NOT NULL,
  request_detail TEXT,
  result_count INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS rag_chunks (
  chunk_id INTEGER PRIMARY KEY AUTOINCREMENT,
  doc_key TEXT NOT NULL,
  doc_type TEXT NOT NULL,
  source_table TEXT NOT NULL,
  chunk_index INTEGER NOT NULL DEFAULT 0,
  content TEXT NOT NULL,
  content_hash TEXT NOT NULL DEFAULT '',
  embedding_model TEXT NOT NULL DEFAULT '',
  embedding_json TEXT NOT NULL DEFAULT '',
  metadata_json TEXT NOT NULL DEFAULT '{}',
  tenant_id TEXT NOT NULL DEFAULT 'default',
  acl_roles TEXT NOT NULL DEFAULT '',
  owner_operator_id TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_rag_chunks_doc_type ON rag_chunks(doc_type);
CREATE INDEX IF NOT EXISTS idx_rag_chunks_doc_type_source ON rag_chunks(doc_type, source_table);
CREATE INDEX IF NOT EXISTS idx_rag_chunks_doc_key_chunk_index ON rag_chunks(doc_key, chunk_index);

CREATE TABLE IF NOT EXISTS uploaded_documents (
  doc_id TEXT PRIMARY KEY,
  tenant_id TEXT NOT NULL DEFAULT 'default',
  owner_operator_id TEXT NOT NULL DEFAULT '',
  owner_role TEXT NOT NULL DEFAULT '',
  filename TEXT NOT NULL DEFAULT '',
  sha256 TEXT NOT NULL DEFAULT '',
  byte_size INTEGER NOT NULL DEFAULT 0,
  page_count INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'queued',
  error TEXT NOT NULL DEFAULT '',
  chunk_count INTEGER NOT NULL DEFAULT 0,
  acl_roles TEXT NOT NULL DEFAULT '',
  uploaded_at TEXT NOT NULL DEFAULT (datetime('now')),
  updated_at TEXT NOT NULL DEFAULT (datetime('now')),
  UNIQUE(tenant_id, owner_operator_id, sha256)
);

CREATE TABLE IF NOT EXISTS rag_meta (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL DEFAULT ''
);

-- -----------------------------------------------------------------------------
-- 3. Analytical SQL Views (RBAC Projected)
-- -----------------------------------------------------------------------------
CREATE VIEW IF NOT EXISTS v_sales_summary AS
SELECT
  o.order_id,
  o.order_number,
  o.order_date,
  substr(o.order_date, 1, 7) || '-01' AS sales_month,
  o.order_status,
  o.sales_channel,
  c.customer_id,
  c.segment AS customer_segment,
  c.country AS customer_country,
  w.code AS warehouse_code,
  pr.promo_code,
  p.product_id,
  p.sku,
  p.name AS product_name,
  p.price_tier,
  cat.name AS category_name,
  oi.quantity,
  oi.unit_price_at_sale,
  oi.unit_cost_at_sale,
  oi.item_discount,
  oi.line_total AS net_item_revenue,
  ROUND(oi.line_total - (oi.quantity * oi.unit_cost_at_sale), 2) AS gross_profit
FROM ecom_order_items oi
JOIN ecom_orders o ON o.order_id = oi.order_id
JOIN ecom_products p ON p.product_id = oi.product_id
JOIN ecom_categories cat ON cat.category_id = p.category_id
JOIN ecom_customers c ON c.customer_id = o.customer_id
JOIN ecom_warehouses w ON w.warehouse_id = o.warehouse_id
LEFT JOIN ecom_promotions pr ON pr.promotion_id = o.promotion_id
WHERE o.order_status IN ('completed', 'shipped');

CREATE VIEW IF NOT EXISTS v_monthly_product_sales AS
SELECT
  sales_month,
  category_name,
  product_id,
  sku,
  product_name,
  price_tier,
  COUNT(DISTINCT order_id) AS order_count,
  SUM(quantity) AS units_sold,
  ROUND(AVG(unit_price_at_sale), 2) AS avg_selling_price,
  MIN(unit_price_at_sale) AS min_selling_price,
  MAX(unit_price_at_sale) AS max_selling_price,
  ROUND(SUM(net_item_revenue), 2) AS total_revenue,
  ROUND(SUM(gross_profit), 2) AS total_gross_profit
FROM v_sales_summary
GROUP BY sales_month, category_name, product_id, sku, product_name, price_tier;

CREATE VIEW IF NOT EXISTS v_monthly_revenue_trend AS
WITH monthly AS (
  SELECT
    substr(order_date, 1, 7) || '-01' AS sales_month,
    COUNT(*) AS total_orders,
    COUNT(DISTINCT customer_id) AS unique_customers,
    ROUND(SUM(subtotal_amount - discount_amount), 2) AS net_merchandise_sales,
    ROUND(SUM(total_amount), 2) AS gross_billed_amount,
    ROUND(AVG(total_amount), 2) AS avg_order_value
  FROM ecom_orders
  WHERE order_status IN ('completed', 'shipped')
  GROUP BY substr(order_date, 1, 7)
)
SELECT
  sales_month,
  total_orders,
  unique_customers,
  net_merchandise_sales,
  gross_billed_amount,
  avg_order_value,
  LAG(net_merchandise_sales) OVER (ORDER BY sales_month) AS prev_month_sales,
  ROUND(
    CASE
      WHEN LAG(net_merchandise_sales) OVER (ORDER BY sales_month) IS NULL THEN NULL
      WHEN LAG(net_merchandise_sales) OVER (ORDER BY sales_month) = 0 THEN NULL
      ELSE ((net_merchandise_sales - LAG(net_merchandise_sales) OVER (ORDER BY sales_month)) / LAG(net_merchandise_sales) OVER (ORDER BY sales_month)) * 100.0
    END, 2
  ) AS mom_growth_pct
FROM monthly
ORDER BY sales_month;

-- -----------------------------------------------------------------------------
-- 4. Krayin + Zoho CRM Domain (Fused with E-Commerce Catalog)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS pipelines (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  is_default INTEGER NOT NULL DEFAULT 0,
  rotting_days INTEGER NOT NULL DEFAULT 14,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS pipeline_stages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  pipeline_id INTEGER NOT NULL REFERENCES pipelines(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  code TEXT NOT NULL,
  probability INTEGER NOT NULL DEFAULT 10,
  sort_order INTEGER NOT NULL DEFAULT 1,
  color TEXT NOT NULL DEFAULT '#3b82f6',
  is_won INTEGER NOT NULL DEFAULT 0,
  is_lost INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS accounts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  industry TEXT NOT NULL DEFAULT '',
  website TEXT NOT NULL DEFAULT '',
  phone TEXT NOT NULL DEFAULT '',
  city TEXT NOT NULL DEFAULT '',
  country TEXT NOT NULL DEFAULT '',
  annual_revenue REAL NOT NULL DEFAULT 0,
  employees INTEGER NOT NULL DEFAULT 0,
  owner_name TEXT NOT NULL DEFAULT 'Alex Morgan',
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS contacts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  first_name TEXT NOT NULL,
  last_name TEXT NOT NULL,
  email TEXT NOT NULL DEFAULT '',
  phone TEXT NOT NULL DEFAULT '',
  job_title TEXT NOT NULL DEFAULT '',
  account_id INTEGER REFERENCES accounts(id) ON DELETE SET NULL,
  lead_source TEXT NOT NULL DEFAULT 'Website',
  city TEXT NOT NULL DEFAULT '',
  owner_name TEXT NOT NULL DEFAULT 'Alex Morgan',
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS leads (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  title TEXT NOT NULL,
  first_name TEXT NOT NULL,
  last_name TEXT NOT NULL,
  email TEXT NOT NULL DEFAULT '',
  phone TEXT NOT NULL DEFAULT '',
  company TEXT NOT NULL DEFAULT '',
  job_title TEXT NOT NULL DEFAULT '',
  source TEXT NOT NULL DEFAULT 'Website',
  status TEXT NOT NULL DEFAULT 'New',
  score INTEGER NOT NULL DEFAULT 50,
  estimated_value REAL NOT NULL DEFAULT 0,
  owner_name TEXT NOT NULL DEFAULT 'Alex Morgan',
  notes TEXT NOT NULL DEFAULT '',
  converted_deal_id INTEGER,
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS deals (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  title TEXT NOT NULL,
  pipeline_id INTEGER NOT NULL REFERENCES pipelines(id) ON DELETE CASCADE,
  stage_id INTEGER NOT NULL REFERENCES pipeline_stages(id) ON DELETE RESTRICT,
  value REAL NOT NULL DEFAULT 0,
  currency TEXT NOT NULL DEFAULT 'USD',
  probability INTEGER NOT NULL DEFAULT 10,
  expected_close_date TEXT NOT NULL DEFAULT '',
  lead_source TEXT NOT NULL DEFAULT 'Inbound',
  contact_id INTEGER REFERENCES contacts(id) ON DELETE SET NULL,
  account_id INTEGER REFERENCES accounts(id) ON DELETE SET NULL,
  owner_name TEXT NOT NULL DEFAULT 'Alex Morgan',
  description TEXT NOT NULL DEFAULT '',
  lost_reason TEXT NOT NULL DEFAULT '',
  custom_fields TEXT NOT NULL DEFAULT '{}',
  stage_entered_at TEXT NOT NULL DEFAULT (datetime('now')),
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS activities (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  type TEXT NOT NULL DEFAULT 'Note',
  title TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  due_at TEXT,
  is_done INTEGER NOT NULL DEFAULT 0,
  priority TEXT NOT NULL DEFAULT 'Medium',
  deal_id INTEGER REFERENCES deals(id) ON DELETE CASCADE,
  lead_id INTEGER REFERENCES leads(id) ON DELETE CASCADE,
  contact_id INTEGER REFERENCES contacts(id) ON DELETE SET NULL,
  account_id INTEGER REFERENCES accounts(id) ON DELETE SET NULL,
  owner_name TEXT NOT NULL DEFAULT 'Alex Morgan',
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS products (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  sku TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  category TEXT NOT NULL DEFAULT 'Electronics',
  brand TEXT NOT NULL DEFAULT '',
  price_tier TEXT NOT NULL DEFAULT 'mid_range',
  unit_cost REAL NOT NULL DEFAULT 0,
  unit_price REAL NOT NULL DEFAULT 0,
  description TEXT NOT NULL DEFAULT '',
  in_stock INTEGER NOT NULL DEFAULT 100,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS quotes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  quote_number TEXT NOT NULL UNIQUE,
  subject TEXT NOT NULL,
  deal_id INTEGER REFERENCES deals(id) ON DELETE SET NULL,
  contact_id INTEGER REFERENCES contacts(id) ON DELETE SET NULL,
  account_id INTEGER REFERENCES accounts(id) ON DELETE SET NULL,
  status TEXT NOT NULL DEFAULT 'Draft',
  valid_until TEXT NOT NULL DEFAULT '',
  subtotal REAL NOT NULL DEFAULT 0,
  discount_amount REAL NOT NULL DEFAULT 0,
  tax_amount REAL NOT NULL DEFAULT 0,
  grand_total REAL NOT NULL DEFAULT 0,
  notes TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS quote_items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  quote_id INTEGER NOT NULL REFERENCES quotes(id) ON DELETE CASCADE,
  product_id INTEGER REFERENCES products(id) ON DELETE SET NULL,
  name TEXT NOT NULL,
  quantity REAL NOT NULL DEFAULT 1,
  unit_price REAL NOT NULL DEFAULT 0,
  discount_pct REAL NOT NULL DEFAULT 0,
  total REAL NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS custom_attributes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  entity_type TEXT NOT NULL DEFAULT 'deal',
  code TEXT NOT NULL,
  label TEXT NOT NULL,
  field_type TEXT NOT NULL DEFAULT 'text',
  options_json TEXT NOT NULL DEFAULT '[]',
  is_required INTEGER NOT NULL DEFAULT 0,
  sort_order INTEGER NOT NULL DEFAULT 1,
  UNIQUE(entity_type, code)
);
