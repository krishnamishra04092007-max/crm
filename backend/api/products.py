"""CRM products catalog routes."""
from __future__ import annotations

from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse

from ..crm.repositories import list_products, mask_product
from ..db.client import get_connection, row_to_dict
from ..policy.pep import authorize_request

router = APIRouter(tags=["products"])


@router.get("/api/products")
def products_get(request: Request, authorization: str | None = Header(default=None)):
    session, err = authorize_request(request, authorization, "products", "read")
    if err or not session:
        return err
    return {"products": list_products(session["role"])}


@router.post("/api/products")
async def products_create(request: Request, authorization: str | None = Header(default=None)):
    session, err = authorize_request(request, authorization, "products", "create")
    if err or not session:
        return err
    body = await request.json()
    if not body.get("name") or not body.get("sku"):
        return JSONResponse({"error": "SKU and product name are required"}, status_code=400)
    conn = get_connection()
    try:
        cur = conn.execute(
            "INSERT INTO products (sku, name, category, unit_price, description, in_stock) VALUES (?, ?, ?, ?, ?, ?)",
            (
                str(body["sku"]).upper(),
                str(body["name"]),
                str(body.get("category") or "Electronics"),
                float(body.get("unit_price") or 0),
                str(body.get("description") or ""),
                int(body.get("in_stock") if body.get("in_stock") is not None else 100),
            ),
        )
        conn.commit()
        product = row_to_dict(conn.execute("SELECT * FROM products WHERE id = ?", (int(cur.lastrowid),)).fetchone())
    finally:
        conn.close()
    return JSONResponse({"product": mask_product(product, session["role"])}, status_code=201)
