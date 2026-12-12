from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from ..db.client import get_connection, row_to_dict, rows_to_dicts

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+\d{1,3}[\s.-]?)?(?:\(\d{2,4}\)[\s.-]?|\d{3}[\s.-])\d{3,4}[\s.-]?\d{4}(?!\d)"
    r"|(?<!\d)\+\d{10,14}(?!\d)"
)


def mask_email(email: str | None, role: str) -> str:
    if role == "manager" or not email:
        return email or ""
    parts = email.split("@")
    if len(parts) != 2:
        return "***"
    if role == "analyst":
        return f"***@{parts[1]}"
    return "restricted@masked"


def mask_phone(phone: str | None, role: str) -> str:
    if role == "manager" or not phone:
        return phone or ""
    digits = re.sub(r"\D", "", phone)
    tail = digits[-4:] if len(digits) >= 4 else phone[-4:]
    return "•••-•••-" + tail


def mask_text_pii(text: str | None, role: str) -> str:
    if role == "manager" or not text:
        return text or ""
    masked = _EMAIL_RE.sub(lambda m: mask_email(m.group(0), role), text)
    masked = _PHONE_RE.sub(lambda m: mask_phone(m.group(0), role), masked)
    return masked


def mask_lead(lead: dict[str, Any] | None, role: str) -> dict[str, Any] | None:
    if not lead:
        return lead
    out = dict(lead)
    out["email"] = mask_email(out.get("email"), role)
    out["phone"] = mask_phone(out.get("phone"), role)
    if out.get("notes"):
        out["notes"] = mask_text_pii(out.get("notes"), role)
    return out


def mask_contact(contact: dict[str, Any] | None, role: str) -> dict[str, Any] | None:
    if not contact:
        return contact
    out = dict(contact)
    out["email"] = mask_email(out.get("email"), role)
    out["phone"] = mask_phone(out.get("phone"), role)
    return out


def mask_account(account: dict[str, Any] | None, role: str) -> dict[str, Any] | None:
    if not account:
        return account
    out = dict(account)
    if out.get("phone"):
        out["phone"] = mask_phone(out.get("phone"), role)
    return out


def mask_activity(activity: dict[str, Any] | None, role: str) -> dict[str, Any] | None:
    if not activity:
        return activity
    out = dict(activity)
    if out.get("title"):
        out["title"] = mask_text_pii(out.get("title"), role)
    if out.get("description"):
        out["description"] = mask_text_pii(out.get("description"), role)
    return out


def mask_product(product: dict[str, Any] | None, role: str) -> dict[str, Any] | None:
    if not product:
        return product
    out = dict(product)
    if role == "intern":
        out["unit_cost"] = None
    return out


def _mask_email(email: str | None, role: str) -> str:
    return mask_email(email, role)


def _mask_phone(phone: str | None, role: str) -> str:
    return mask_phone(phone, role)


def _days_since(iso_str: str | None) -> int:
    if not iso_str:
        return 0
    try:
        clean = iso_str.replace(" ", "T")
        if not clean.endswith("Z") and "+" not in clean:
            clean += "Z"
        dt = datetime.fromisoformat(clean.replace("Z", "+00:00"))
        delta = datetime.now(timezone.utc) - dt
        return max(0, int(delta.total_seconds() // 86400))
    except Exception:
        return 0


def list_pipelines() -> list[dict[str, Any]]:
    conn = get_connection()
    try:
        pipelines = rows_to_dicts(conn.execute("SELECT * FROM pipelines ORDER BY is_default DESC, id ASC").fetchall())
        stages = rows_to_dicts(
            conn.execute("SELECT * FROM pipeline_stages ORDER BY pipeline_id ASC, sort_order ASC, id ASC").fetchall()
        )
        for p in pipelines:
            p["stages"] = [s for s in stages if s["pipeline_id"] == p["id"]]
        return pipelines
    finally:
        conn.close()


def list_deals(
    *,
    pipeline_id: int | None = None,
    stage_id: int | None = None,
    search: str | None = None,
    owner: str | None = None,
    role: str = "manager",
) -> list[dict[str, Any]]:
    where: list[str] = []
    params: list[Any] = []
    if pipeline_id:
        where.append("d.pipeline_id = ?")
        params.append(pipeline_id)
    if stage_id:
        where.append("d.stage_id = ?")
        params.append(stage_id)
    if owner:
        where.append("d.owner_name = ?")
        params.append(owner)
    if search:
        q = f"%{search}%"
        where.append("(d.title LIKE ? OR a.name LIKE ? OR c.first_name || ' ' || c.last_name LIKE ?)")
        params.extend([q, q, q])

    where_sql = f"WHERE {' AND '.join(where)}" if where else ""
    sql = f"""
        SELECT
          d.*,
          ps.name AS stage_name,
          ps.color AS stage_color,
          ps.probability AS stage_probability,
          ps.is_won AS stage_is_won,
          ps.is_lost AS stage_is_lost,
          p.rotting_days AS pipeline_rotting_days,
          TRIM(COALESCE(c.first_name, '') || ' ' || COALESCE(c.last_name, '')) AS contact_name,
          c.email AS contact_email,
          a.name AS account_name
        FROM deals d
        JOIN pipeline_stages ps ON ps.id = d.stage_id
        JOIN pipelines p ON p.id = d.pipeline_id
        LEFT JOIN contacts c ON c.id = d.contact_id
        LEFT JOIN accounts a ON a.id = d.account_id
        {where_sql}
        ORDER BY d.updated_at DESC, d.id DESC
    """
    conn = get_connection()
    try:
        rows = rows_to_dicts(conn.execute(sql, params).fetchall())
        for d in rows:
            if d.get("contact_email"):
                d["contact_email"] = _mask_email(d["contact_email"], role)
        return rows
    finally:
        conn.close()


def get_deal_by_id(deal_id: int, role: str = "manager") -> dict[str, Any] | None:
    sql = """
        SELECT
          d.*,
          ps.name AS stage_name,
          ps.color AS stage_color,
          ps.probability AS stage_probability,
          ps.is_won AS stage_is_won,
          ps.is_lost AS stage_is_lost,
          p.rotting_days AS pipeline_rotting_days,
          TRIM(COALESCE(c.first_name, '') || ' ' || COALESCE(c.last_name, '')) AS contact_name,
          c.email AS contact_email,
          a.name AS account_name
        FROM deals d
        JOIN pipeline_stages ps ON ps.id = d.stage_id
        JOIN pipelines p ON p.id = d.pipeline_id
        LEFT JOIN contacts c ON c.id = d.contact_id
        LEFT JOIN accounts a ON a.id = d.account_id
        WHERE d.id = ?
    """
    conn = get_connection()
    try:
        row = row_to_dict(conn.execute(sql, (deal_id,)).fetchone())
        if row and row.get("contact_email"):
            row["contact_email"] = _mask_email(row["contact_email"], role)
        return row
    finally:
        conn.close()


def list_leads(*, status: str | None = None, search: str | None = None, role: str = "manager") -> list[dict[str, Any]]:
    where: list[str] = []
    params: list[Any] = []
    if status and status != "All":
        where.append("status = ?")
        params.append(status)
    if search:
        q = f"%{search}%"
        where.append("(title LIKE ? OR first_name LIKE ? OR last_name LIKE ? OR company LIKE ? OR email LIKE ?)")
        params.extend([q, q, q, q, q])

    where_sql = f"WHERE {' AND '.join(where)}" if where else ""
    conn = get_connection()
    try:
        rows = rows_to_dicts(
            conn.execute(f"SELECT * FROM leads {where_sql} ORDER BY score DESC, id DESC", params).fetchall()
        )
        return [mask_lead(l, role) for l in rows if l is not None]
    finally:
        conn.close()


def list_contacts(search: str | None = None, role: str = "manager") -> list[dict[str, Any]]:
    params: list[Any] = []
    where_sql = ""
    if search:
        q = f"%{search}%"
        where_sql = "WHERE c.first_name LIKE ? OR c.last_name LIKE ? OR c.email LIKE ? OR a.name LIKE ?"
        params.extend([q, q, q, q])

    conn = get_connection()
    try:
        rows = rows_to_dicts(
            conn.execute(
                f"""
                SELECT c.*, a.name AS account_name
                FROM contacts c
                LEFT JOIN accounts a ON a.id = c.account_id
                {where_sql}
                ORDER BY c.id DESC
                """,
                params,
            ).fetchall()
        )
        return [mask_contact(c, role) for c in rows if c is not None]
    finally:
        conn.close()


def list_accounts(search: str | None = None, role: str = "manager") -> list[dict[str, Any]]:
    conn = get_connection()
    try:
        if search:
            q = f"%{search}%"
            rows = rows_to_dicts(
                conn.execute(
                    "SELECT * FROM accounts WHERE name LIKE ? OR industry LIKE ? OR city LIKE ? ORDER BY id DESC",
                    (q, q, q),
                ).fetchall()
            )
        else:
            rows = rows_to_dicts(conn.execute("SELECT * FROM accounts ORDER BY id DESC").fetchall())
        return [mask_account(a, role) for a in rows if a is not None]
    finally:
        conn.close()


def list_activities(
    *,
    deal_id: int | None = None,
    lead_id: int | None = None,
    act_type: str | None = None,
    only_open: bool = False,
    role: str = "manager",
) -> list[dict[str, Any]]:
    where: list[str] = []
    params: list[Any] = []
    if deal_id:
        where.append("act.deal_id = ?")
        params.append(deal_id)
    if lead_id:
        where.append("act.lead_id = ?")
        params.append(lead_id)
    if act_type and act_type != "All":
        where.append("act.type = ?")
        params.append(act_type)
    if only_open:
        where.append("act.is_done = 0")

    where_sql = f"WHERE {' AND '.join(where)}" if where else ""
    conn = get_connection()
    try:
        rows = rows_to_dicts(
            conn.execute(
                f"""
                SELECT act.*,
                  d.title AS deal_title,
                  TRIM(COALESCE(c.first_name, '') || ' ' || COALESCE(c.last_name, '')) AS contact_name
                FROM activities act
                LEFT JOIN deals d ON d.id = act.deal_id
                LEFT JOIN contacts c ON c.id = act.contact_id
                {where_sql}
                ORDER BY act.is_done ASC, COALESCE(act.due_at, act.created_at) DESC, act.id DESC
                """,
                params,
            ).fetchall()
        )
        return [mask_activity(a, role) for a in rows if a is not None]
    finally:
        conn.close()


def list_products(role: str = "manager") -> list[dict[str, Any]]:
    conn = get_connection()
    try:
        rows = rows_to_dicts(conn.execute("SELECT * FROM products ORDER BY id ASC").fetchall())
        for p in rows:
            if role == "intern":
                p["unit_cost"] = None
        return rows
    finally:
        conn.close()


def list_quotes(deal_id: int | None = None) -> list[dict[str, Any]]:
    conn = get_connection()
    try:
        sql = """
            SELECT q.*, d.title AS deal_title,
              TRIM(COALESCE(c.first_name, '') || ' ' || COALESCE(c.last_name, '')) AS contact_name,
              a.name AS account_name
            FROM quotes q
            LEFT JOIN deals d ON d.id = q.deal_id
            LEFT JOIN contacts c ON c.id = q.contact_id
            LEFT JOIN accounts a ON a.id = q.account_id
        """
        if deal_id:
            quotes = rows_to_dicts(conn.execute(sql + " WHERE q.deal_id = ? ORDER BY q.id DESC", (deal_id,)).fetchall())
        else:
            quotes = rows_to_dicts(conn.execute(sql + " ORDER BY q.id DESC").fetchall())

        items = rows_to_dicts(conn.execute("SELECT * FROM quote_items ORDER BY id ASC").fetchall())
        for q in quotes:
            q["items"] = [it for it in items if it["quote_id"] == q["id"]]
        return quotes
    finally:
        conn.close()


def list_custom_attributes(entity_type: str | None = None) -> list[dict[str, Any]]:
    conn = get_connection()
    try:
        if entity_type:
            return rows_to_dicts(
                conn.execute(
                    "SELECT * FROM custom_attributes WHERE entity_type = ? ORDER BY sort_order ASC, id ASC",
                    (entity_type,),
                ).fetchall()
            )
        return rows_to_dicts(
            conn.execute("SELECT * FROM custom_attributes ORDER BY entity_type ASC, sort_order ASC, id ASC").fetchall()
        )
    finally:
        conn.close()


def get_dashboard_summary(role: str = "manager") -> dict[str, Any]:
    deals = list_deals(role=role)
    leads = list_leads(role=role)
    activities = list_activities(role=role)
    pipelines = list_pipelines()

    open_deals = [d for d in deals if not d.get("stage_is_won") and not d.get("stage_is_lost")]
    won_deals = [d for d in deals if d.get("stage_is_won") == 1]
    lost_deals = [d for d in deals if d.get("stage_is_lost") == 1]

    total_pipeline = sum(float(d.get("value") or 0) for d in open_deals)
    weighted_forecast = sum((float(d.get("value") or 0) * float(d.get("probability") or 0)) / 100.0 for d in open_deals)
    won_revenue = sum(float(d.get("value") or 0) for d in won_deals)
    closed_cnt = len(won_deals) + len(lost_deals)
    win_rate = round((len(won_deals) / closed_cnt) * 100) if closed_cnt > 0 else 0

    rotting_deals = [
        d for d in open_deals if _days_since(d.get("stage_entered_at")) > int(d.get("pipeline_rotting_days") or 14)
    ]

    conn = get_connection()
    try:
        monthly_trend = rows_to_dicts(
            conn.execute(
                """
                SELECT
                  substr(o.order_date, 1, 7) AS ym,
                  COUNT(*) AS order_count,
                  ROUND(SUM(CASE WHEN o.sales_channel = 'web' THEN o.total_amount ELSE 0 END), 2) AS web_sales,
                  ROUND(SUM(CASE WHEN o.sales_channel = 'mobile_app' THEN o.total_amount ELSE 0 END), 2) AS mobile_sales,
                  ROUND(SUM(CASE WHEN o.sales_channel = 'b2b_portal' THEN o.total_amount ELSE 0 END), 2) AS b2b_sales,
                  ROUND(SUM(o.total_amount), 2) AS total_sales
                FROM ecom_orders o
                WHERE o.order_status IN ('completed', 'shipped')
                GROUP BY substr(o.order_date, 1, 7)
                ORDER BY ym ASC
                """
            ).fetchall()
        )

        cat_rows = rows_to_dicts(
            conn.execute(
                """
                SELECT
                  cat.name AS category,
                  ROUND(SUM(oi.line_total), 2) AS revenue,
                  ROUND(SUM(oi.line_total - oi.quantity * oi.unit_cost_at_sale), 2) AS gross_profit,
                  SUM(oi.quantity) AS units
                FROM ecom_order_items oi
                JOIN ecom_orders o ON o.order_id = oi.order_id
                JOIN ecom_products p ON p.product_id = oi.product_id
                JOIN ecom_categories cat ON cat.category_id = p.category_id
                WHERE o.order_status IN ('completed', 'shipped')
                GROUP BY cat.category_id
                ORDER BY revenue DESC
                """
            ).fetchall()
        )

        order_status_rows = rows_to_dicts(
            conn.execute(
                """
                SELECT order_status, COUNT(*) AS cnt, ROUND(SUM(total_amount), 2) AS amount
                FROM ecom_orders
                GROUP BY order_status
                """
            ).fetchall()
        )
    finally:
        conn.close()

    total_cat_rev = sum(float(c.get("revenue") or 0) for c in cat_rows)
    total_ecom_orders = sum(int(r.get("cnt") or 0) for r in order_status_rows)
    captured_orders = sum(
        int(r.get("cnt") or 0) for r in order_status_rows if r.get("order_status") in ("completed", "shipped")
    )
    collection_rate = round((captured_orders / total_ecom_orders) * 100) if total_ecom_orders > 0 else 0
    total_ecom_revenue = round(sum(float(m.get("total_sales") or 0) for m in monthly_trend), 2)

    open_leads = [l for l in leads if l.get("status") not in ("Converted", "Unqualified")]
    open_tasks = [a for a in activities if int(a.get("is_done") or 0) == 0 and a.get("type") not in ("Note", "StageChange")]

    default_pipeline = pipelines[0] if pipelines else None
    stage_breakdown = []
    if default_pipeline:
        for st in default_pipeline["stages"]:
            st_deals = [d for d in deals if d["stage_id"] == st["id"]]
            stage_breakdown.append(
                {
                    "id": st["id"],
                    "name": st["name"],
                    "color": st["color"],
                    "count": len(st_deals),
                    "value": sum(float(d.get("value") or 0) for d in st_deals),
                }
            )

    return {
        "role": role,
        "kpis": {
            "totalEcomRevenue": total_ecom_revenue,
            "totalEcomOrders": total_ecom_orders,
            "collectionRate": collection_rate,
            "totalPipelineValue": total_pipeline,
            "weightedForecast": weighted_forecast,
            "wonRevenue": won_revenue,
            "winRate": win_rate,
            "openDealsCount": len(open_deals),
            "rottingDealsCount": len(rotting_deals),
            "activeLeadsCount": len(open_leads),
            "openTasksCount": len(open_tasks),
        },
        "monthlyTrend": monthly_trend,
        "categoryBreakdown": [
            {
                "category": c["category"],
                "revenue": c["revenue"],
                "gross_profit": None if role == "intern" else c["gross_profit"],
                "units": c["units"],
                "share_pct": round((float(c["revenue"]) / total_cat_rev) * 100) if total_cat_rev > 0 else 0,
            }
            for c in cat_rows
        ],
        "orderStatusRows": order_status_rows,
        "stageBreakdown": stage_breakdown,
        "rottingDeals": rotting_deals[:5],
        "upcomingActivities": open_tasks[:6],
    }
