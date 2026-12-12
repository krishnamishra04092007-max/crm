"""CRM quotes CRUD routes."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse

from ..crm.repositories import list_quotes
from ..db.client import get_connection, row_to_dict
from ..policy.pep import authorize_request

router = APIRouter(tags=["quotes"])


@router.get("/api/quotes")
def quotes_get(
    request: Request,
    dealId: int | None = None,
    authorization: str | None = Header(default=None),
):
    _, err = authorize_request(request, authorization, "quotes", "read")
    if err:
        return err
    return {"quotes": list_quotes(dealId)}


@router.post("/api/quotes")
async def quotes_create(request: Request, authorization: str | None = Header(default=None)):
    _, err = authorize_request(request, authorization, "quotes", "create")
    if err:
        return err
    body = await request.json()
    if not body.get("subject"):
        return JSONResponse({"error": "Quote subject is required"}, status_code=400)

    raw_items = body.get("items") if isinstance(body.get("items"), list) else []
    computed_items = []
    for item in raw_items:
        qty = float(item.get("quantity") or 1)
        price = float(item.get("unit_price") or 0)
        disc = float(item.get("discount_pct") or 0)
        total = qty * price * (1.0 - disc / 100.0)
        computed_items.append(
            {
                "product_id": int(item["product_id"]) if item.get("product_id") else None,
                "name": str(item.get("name") or "Line Item"),
                "quantity": qty,
                "unit_price": price,
                "discount_pct": disc,
                "total": total,
            }
        )

    subtotal = sum(it["total"] for it in computed_items)
    disc_amt = float(body.get("discount_amount") or 0)
    tax_amt = float(body.get("tax_amount") or 0)
    grand_total = max(0.0, subtotal - disc_amt + tax_amt)

    conn = get_connection()
    try:
        cnt = int(conn.execute("SELECT COUNT(*) AS c FROM quotes").fetchone()["c"])
        quote_number = f"QT-2026-{cnt + 1:03d}"
        valid_until = str(
            body.get("valid_until") or (datetime.now(timezone.utc) + timedelta(days=30)).strftime("%Y-%m-%d")
        )
        q_cur = conn.execute(
            """
            INSERT INTO quotes (
              quote_number, subject, deal_id, contact_id, account_id, status,
              valid_until, subtotal, discount_amount, tax_amount, grand_total, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                quote_number,
                str(body["subject"]),
                int(body["deal_id"]) if body.get("deal_id") else None,
                int(body["contact_id"]) if body.get("contact_id") else None,
                int(body["account_id"]) if body.get("account_id") else None,
                str(body.get("status") or "Draft"),
                valid_until,
                subtotal,
                disc_amt,
                tax_amt,
                grand_total,
                str(body.get("notes") or ""),
            ),
        )
        quote_id = int(q_cur.lastrowid)
        for it in computed_items:
            conn.execute(
                "INSERT INTO quote_items (quote_id, product_id, name, quantity, unit_price, discount_pct, total) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (quote_id, it["product_id"], it["name"], it["quantity"], it["unit_price"], it["discount_pct"], it["total"]),
            )
        conn.commit()
    finally:
        conn.close()

    created = next((q for q in list_quotes() if q["id"] == quote_id), None)
    return JSONResponse({"quote": created}, status_code=201)


@router.patch("/api/quotes/{quote_id}")
async def quote_update(quote_id: int, request: Request, authorization: str | None = Header(default=None)):
    _, err = authorize_request(request, authorization, "quotes", "update")
    if err:
        return err
    body = await request.json()
    conn = get_connection()
    try:
        conn.execute("UPDATE quotes SET status = COALESCE(?, status) WHERE id = ?", (body.get("status"), quote_id))
        conn.commit()
        quote = row_to_dict(conn.execute("SELECT * FROM quotes WHERE id = ?", (quote_id,)).fetchone())
    finally:
        conn.close()
    return {"quote": quote}


@router.delete("/api/quotes/{quote_id}")
def quote_delete(quote_id: int, request: Request, authorization: str | None = Header(default=None)):
    _, err = authorize_request(request, authorization, "quotes", "delete")
    if err:
        return err
    conn = get_connection()
    try:
        conn.execute("DELETE FROM quotes WHERE id = ?", (quote_id,))
        conn.commit()
    finally:
        conn.close()
    return {"deleted": True}
