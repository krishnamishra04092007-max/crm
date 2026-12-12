"use client";

import Link from "next/link";
import React, { useCallback, useEffect, useState } from "react";
import { FileSpreadsheet, Package, Plus, Trash2, X } from "lucide-react";
import type { Deal, Product, Quote } from "@/frontend/types";
import { formatCurrency } from "@/frontend/lib/format";
import { useRbac } from "@/frontend/providers/RbacProvider";

interface DraftItem {
  product_id: string;
  name: string;
  quantity: number;
  unit_price: number;
  discount_pct: number;
}

export default function QuotesAndProductsPage() {
  const { session } = useRbac();
  const [tab, setTab] = useState<"quotes" | "products">("quotes");
  const [quotes, setQuotes] = useState<Quote[]>([]);
  const [quotesDeniedReason, setQuotesDeniedReason] = useState("");
  const [products, setProducts] = useState<Product[]>([]);
  const [deals, setDeals] = useState<Deal[]>([]);

  // Quote modal
  const [quoteModal, setQuoteModal] = useState(false);
  const [qSubject, setQSubject] = useState("");
  const [qDealId, setQDealId] = useState("");
  const [qDiscount, setQDiscount] = useState("0");
  const [qTax, setQTax] = useState("0");
  const [qNotes, setQNotes] = useState("");
  const [qItems, setQItems] = useState<DraftItem[]>([
    { product_id: "", name: "", quantity: 1, unit_price: 0, discount_pct: 0 },
  ]);

  // Product modal
  const [prodModal, setProdModal] = useState(false);
  const [pSku, setPSku] = useState("");
  const [pName, setPName] = useState("");
  const [pCategory, setPCategory] = useState("Subscriptions");
  const [pPrice, setPPrice] = useState("500");
  const [pDesc, setPDesc] = useState("");

  const loadAll = useCallback(async () => {
    const [qRes, pRes, dRes] = await Promise.all([
      fetch("/api/quotes", { cache: "no-store" }),
      fetch("/api/products", { cache: "no-store" }),
      fetch("/api/deals", { cache: "no-store" }),
    ]);
    if (qRes.status === 403) {
      const qErr = await qRes.json();
      setQuotes([]);
      setQuotesDeniedReason(qErr.reason || qErr.error || "Quotes access is restricted for your role.");
      setTab("products");
    } else if (qRes.ok) {
      setQuotesDeniedReason("");
      setQuotes((await qRes.json()).quotes || []);
    }
    if (pRes.ok) setProducts((await pRes.json()).products || []);
    if (dRes.ok) setDeals((await dRes.json()).deals || []);
  }, []);

  useEffect(() => {
    if (!session) return;
    let active = true;
    Promise.all([
      fetch("/api/quotes", { cache: "no-store" }).then(async (r) => ({ status: r.status, ok: r.ok, data: await r.json() })),
      fetch("/api/products", { cache: "no-store" }).then((r) => (r.ok ? r.json() : { products: [] })),
      fetch("/api/deals", { cache: "no-store" }).then((r) => (r.ok ? r.json() : { deals: [] })),
    ]).then(([qRes, pJson, dJson]) => {
      if (!active) return;
      if (qRes.status === 403) {
        setQuotes([]);
        setQuotesDeniedReason(qRes.data?.reason || qRes.data?.error || "Quotes access is restricted for your role.");
        setTab("products");
      } else if (qRes.ok) {
        setQuotesDeniedReason("");
        setQuotes(qRes.data?.quotes || []);
      }
      setProducts(pJson.products || []);
      setDeals(dJson.deals || []);
      const dParam = new URLSearchParams(window.location.search).get("dealId");
      if (dParam) setQDealId(dParam);
    });
    return () => {
      active = false;
    };
  }, [session, session?.role]);

  const handleSelectProductForRow = (idx: number, productId: string) => {
    const prod = products.find((p) => String(p.id) === productId);
    setQItems((prev) =>
      prev.map((row, i) =>
        i === idx
          ? {
              ...row,
              product_id: productId,
              name: prod ? prod.name : row.name,
              unit_price: prod ? prod.unit_price : row.unit_price,
            }
          : row
      )
    );
  };

  const subtotal = qItems.reduce(
    (s, it) => s + Number(it.quantity || 0) * Number(it.unit_price || 0) * (1 - Number(it.discount_pct || 0) / 100),
    0
  );
  const grandTotal = Math.max(0, subtotal - Number(qDiscount || 0) + Number(qTax || 0));

  const handleCreateQuote = async (e: React.FormEvent) => {
    e.preventDefault();
    const linkedDeal = deals.find((d) => String(d.id) === qDealId);
    const res = await fetch("/api/quotes", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        subject: qSubject,
        deal_id: qDealId ? Number(qDealId) : null,
        contact_id: linkedDeal?.contact_id ?? null,
        account_id: linkedDeal?.account_id ?? null,
        discount_amount: Number(qDiscount || 0),
        tax_amount: Number(qTax || 0),
        notes: qNotes,
        items: qItems.filter((i) => i.name.trim()),
      }),
    });
    if (res.ok) {
      setQuoteModal(false);
      setQSubject("");
      setQNotes("");
      setQItems([{ product_id: "", name: "", quantity: 1, unit_price: 0, discount_pct: 0 }]);
      loadAll();
    }
  };

  const handleQuoteStatus = async (id: number, status: Quote["status"]) => {
    await fetch(`/api/quotes/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status }),
    });
    loadAll();
  };

  const handleDeleteQuote = async (id: number) => {
    await fetch(`/api/quotes/${id}`, { method: "DELETE" });
    loadAll();
  };

  const handleCreateProduct = async (e: React.FormEvent) => {
    e.preventDefault();
    const res = await fetch("/api/products", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        sku: pSku,
        name: pName,
        category: pCategory,
        unit_price: Number(pPrice || 0),
        description: pDesc,
      }),
    });
    if (res.ok) {
      setProdModal(false);
      setPSku("");
      setPName("");
      setPDesc("");
      loadAll();
    }
  };

  return (
    <div className="max-w-[1380px] mx-auto space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Products &amp; Quotes</h1>
          <p className="text-xs text-slate-500">Manage SKU catalog and generate deal proposals with line items.</p>
        </div>

        <div className="flex items-center gap-2.5">
          <div className="flex items-center bg-white border border-slate-200 rounded-lg p-0.5">
            <button
              onClick={() => setTab("quotes")}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold ${
                tab === "quotes" ? "bg-slate-900 text-white" : "text-slate-600"
              }`}
            >
              <FileSpreadsheet className="w-3.5 h-3.5" /> Quotes ({quotes.length})
            </button>
            <button
              onClick={() => setTab("products")}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold ${
                tab === "products" ? "bg-slate-900 text-white" : "text-slate-600"
              }`}
            >
              <Package className="w-3.5 h-3.5" /> Products ({products.length})
            </button>
          </div>

          {tab === "quotes" ? (
            !quotesDeniedReason && (
              <button
                onClick={() => setQuoteModal(true)}
                className="inline-flex items-center gap-1.5 bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold px-3.5 py-2 rounded-lg"
              >
                <Plus className="w-4 h-4" /> New Quote
              </button>
            )
          ) : (
            session?.role === "manager" && (
              <button
                onClick={() => setProdModal(true)}
                className="inline-flex items-center gap-1.5 bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold px-3.5 py-2 rounded-lg"
              >
                <Plus className="w-4 h-4" /> Add Product
              </button>
            )
          )}
        </div>
      </div>

      {tab === "quotes" ? (
        quotesDeniedReason ? (
          <div className="bg-rose-50 border border-rose-200 rounded-xl p-5 text-xs text-rose-800 space-y-2">
            <div className="font-bold">ACCESS DENIED (403)</div>
            <p>{quotesDeniedReason}</p>
          </div>
        ) : (
        <div className="space-y-3">
          {quotes.map((q) => (
            <div key={q.id} className="bg-white rounded-xl border border-slate-200 p-4 shadow-xs">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-mono font-bold px-2 py-0.5 rounded bg-slate-100 text-slate-700">
                      {q.quote_number}
                    </span>
                    <h3 className="text-sm font-bold text-slate-900">{q.subject}</h3>
                  </div>
                  <div className="text-xs text-slate-500 mt-1 flex flex-wrap gap-3">
                    {q.deal_title && (
                      <Link href={`/deals/${q.deal_id}`} className="text-blue-600 hover:underline font-medium">
                        Deal: {q.deal_title}
                      </Link>
                    )}
                    {q.account_name && <span>Account: {q.account_name}</span>}
                    <span>Valid until: {q.valid_until || "—"}</span>
                  </div>
                </div>

                <div className="flex items-center gap-3">
                  <div className="text-right">
                    <div className="text-base font-bold text-slate-900">{formatCurrency(q.grand_total)}</div>
                    <div className="text-[11px] text-slate-400">Grand Total</div>
                  </div>
                  <select
                    value={q.status}
                    onChange={(e) => handleQuoteStatus(q.id, e.target.value as Quote["status"])}
                    className="text-xs font-semibold border border-slate-200 rounded-lg px-2.5 py-1.5 bg-white"
                  >
                    <option value="Draft">Draft</option>
                    <option value="Sent">Sent</option>
                    <option value="Accepted">Accepted</option>
                    <option value="Rejected">Rejected</option>
                  </select>
                  <button
                    onClick={() => handleDeleteQuote(q.id)}
                    className="p-1.5 rounded-lg text-slate-400 hover:text-rose-600 hover:bg-rose-50"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>

              {q.items && q.items.length > 0 && (
                <div className="mt-3 pt-3 border-t border-slate-100">
                  <table className="w-full text-xs text-left">
                    <thead>
                      <tr className="text-slate-400 border-b border-slate-100">
                        <th className="pb-1.5 font-medium">Item</th>
                        <th className="pb-1.5 font-medium">Qty</th>
                        <th className="pb-1.5 font-medium">Unit Price</th>
                        <th className="pb-1.5 font-medium text-right">Line Total</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-50">
                      {q.items.map((it) => (
                        <tr key={it.id}>
                          <td className="py-1.5 font-medium text-slate-800">{it.name}</td>
                          <td className="py-1.5 text-slate-600">{it.quantity}</td>
                          <td className="py-1.5 text-slate-600">{formatCurrency(it.unit_price)}</td>
                          <td className="py-1.5 text-right font-semibold text-slate-900">{formatCurrency(it.total)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          ))}
        </div>
        )
      ) : (
        <div className="bg-white rounded-xl border border-slate-200 shadow-xs overflow-hidden">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="bg-slate-50 border-b border-slate-200 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                <th className="py-3 px-4">SKU</th>
                <th className="py-3 px-4">Product Name</th>
                <th className="py-3 px-4">Category</th>
                <th className="py-3 px-4">Unit Price</th>
                <th className="py-3 px-4">Description</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-sm">
              {products.map((p) => (
                <tr key={p.id} className="hover:bg-slate-50/70">
                  <td className="py-3 px-4 font-mono text-xs font-semibold text-slate-700">{p.sku}</td>
                  <td className="py-3 px-4 font-semibold text-slate-900">{p.name}</td>
                  <td className="py-3 px-4 text-xs">
                    <span className="px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-700 font-medium">{p.category}</span>
                  </td>
                  <td className="py-3 px-4 font-bold text-slate-900">{formatCurrency(p.unit_price)}</td>
                  <td className="py-3 px-4 text-xs text-slate-500">{p.description}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Create Quote Modal */}
      {quoteModal && (
        <div className="fixed inset-0 bg-slate-900/50 backdrop-blur-xs z-50 flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl border border-slate-200 shadow-2xl w-full max-w-2xl max-h-[90vh] overflow-y-auto">
            <div className="flex items-center justify-between px-5 py-4 border-b border-slate-200">
              <h2 className="text-base font-bold text-slate-900">Create Quote</h2>
              <button onClick={() => setQuoteModal(false)} className="p-1.5 rounded-lg text-slate-400 hover:bg-slate-100">
                <X className="w-4 h-4" />
              </button>
            </div>
            <form onSubmit={handleCreateQuote} className="p-5 space-y-4">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Quote Subject *</label>
                  <input required value={qSubject} onChange={(e) => setQSubject(e.target.value)} placeholder="Annual Enterprise Proposal" className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm" />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Linked Deal</label>
                  <select value={qDealId} onChange={(e) => setQDealId(e.target.value)} className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm">
                    <option value="">Select Deal...</option>
                    {deals.map((d) => (
                      <option key={d.id} value={d.id}>{d.title}</option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-slate-700">Line Items</span>
                  <button
                    type="button"
                    onClick={() =>
                      setQItems((prev) => [...prev, { product_id: "", name: "", quantity: 1, unit_price: 0, discount_pct: 0 }])
                    }
                    className="text-xs font-semibold text-blue-600 hover:underline"
                  >
                    + Add Line Item
                  </button>
                </div>
                {qItems.map((row, idx) => (
                  <div key={idx} className="grid grid-cols-12 gap-2 items-center">
                    <select
                      value={row.product_id}
                      onChange={(e) => handleSelectProductForRow(idx, e.target.value)}
                      className="col-span-4 border border-slate-200 rounded-lg px-2 py-1.5 text-xs"
                    >
                      <option value="">Custom or Pick SKU...</option>
                      {products.map((p) => (
                        <option key={p.id} value={p.id}>{p.name}</option>
                      ))}
                    </select>
                    <input
                      placeholder="Item name"
                      value={row.name}
                      onChange={(e) =>
                        setQItems((prev) => prev.map((r, i) => (i === idx ? { ...r, name: e.target.value } : r)))
                      }
                      className="col-span-4 border border-slate-200 rounded-lg px-2 py-1.5 text-xs"
                    />
                    <input
                      type="number"
                      min="1"
                      value={row.quantity}
                      onChange={(e) =>
                        setQItems((prev) => prev.map((r, i) => (i === idx ? { ...r, quantity: Number(e.target.value) } : r)))
                      }
                      className="col-span-2 border border-slate-200 rounded-lg px-2 py-1.5 text-xs"
                    />
                    <input
                      type="number"
                      value={row.unit_price}
                      onChange={(e) =>
                        setQItems((prev) => prev.map((r, i) => (i === idx ? { ...r, unit_price: Number(e.target.value) } : r)))
                      }
                      className="col-span-2 border border-slate-200 rounded-lg px-2 py-1.5 text-xs"
                    />
                  </div>
                ))}
              </div>

              <div className="grid grid-cols-3 gap-3 bg-slate-50 p-3 rounded-xl border border-slate-200">
                <div>
                  <label className="block text-[11px] font-semibold text-slate-600 mb-1">Discount ($)</label>
                  <input type="number" value={qDiscount} onChange={(e) => setQDiscount(e.target.value)} className="w-full border border-slate-200 rounded-lg px-2.5 py-1.5 text-xs bg-white" />
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-slate-600 mb-1">Tax ($)</label>
                  <input type="number" value={qTax} onChange={(e) => setQTax(e.target.value)} className="w-full border border-slate-200 rounded-lg px-2.5 py-1.5 text-xs bg-white" />
                </div>
                <div className="text-right flex flex-col justify-center">
                  <span className="text-[11px] text-slate-500">Grand Total</span>
                  <span className="text-base font-bold text-slate-900">{formatCurrency(grandTotal)}</span>
                </div>
              </div>

              <div className="flex justify-end gap-2">
                <button type="button" onClick={() => setQuoteModal(false)} className="px-4 py-2 rounded-lg border border-slate-200 text-xs font-semibold">Cancel</button>
                <button type="submit" className="px-4 py-2 rounded-lg bg-blue-600 text-white text-xs font-semibold">Save Quote</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Create Product Modal */}
      {prodModal && (
        <div className="fixed inset-0 bg-slate-900/50 backdrop-blur-xs z-50 flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl border border-slate-200 shadow-2xl w-full max-w-md">
            <div className="flex items-center justify-between px-5 py-4 border-b border-slate-200">
              <h2 className="text-base font-bold text-slate-900">Add Product</h2>
              <button onClick={() => setProdModal(false)} className="p-1.5 rounded-lg text-slate-400 hover:bg-slate-100">
                <X className="w-4 h-4" />
              </button>
            </div>
            <form onSubmit={handleCreateProduct} className="p-5 space-y-3">
              <div className="grid grid-cols-2 gap-3">
                <input required placeholder="SKU *" value={pSku} onChange={(e) => setPSku(e.target.value)} className="border border-slate-200 rounded-lg px-3 py-2 text-sm" />
                <input type="number" placeholder="Unit Price ($)" value={pPrice} onChange={(e) => setPPrice(e.target.value)} className="border border-slate-200 rounded-lg px-3 py-2 text-sm" />
              </div>
              <input required placeholder="Product Name *" value={pName} onChange={(e) => setPName(e.target.value)} className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm" />
              <select value={pCategory} onChange={(e) => setPCategory(e.target.value)} className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm">
                <option>Subscriptions</option>
                <option>Services</option>
                <option>Add-ons</option>
                <option>Hardware</option>
              </select>
              <textarea rows={2} placeholder="Description" value={pDesc} onChange={(e) => setPDesc(e.target.value)} className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm" />
              <div className="flex justify-end gap-2 pt-2">
                <button type="button" onClick={() => setProdModal(false)} className="px-4 py-2 rounded-lg border border-slate-200 text-xs font-semibold">Cancel</button>
                <button type="submit" className="px-4 py-2 rounded-lg bg-blue-600 text-white text-xs font-semibold">Create Product</button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
