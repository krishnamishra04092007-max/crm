"""Table-driven SQLite document extraction for RAG ingestion driven by domain config."""
from __future__ import annotations

from typing import Any

from ..db.client import get_connection, rows_to_dicts
from ..domain import IngestionSourceConfig, get_domain_config


def _num_or_int(val: float | int | None) -> int | float:
    if val is None:
        return 0
    n = round(float(val), 2)
    return int(n) if n.is_integer() else n


def _fmt_num(val: float | int | None) -> str:
    if val is None:
        return "0"
    n = round(float(val), 2)
    if n.is_integer():
        return str(int(n))
    return f"{n:.2f}".rstrip("0").rstrip(".")


def _coerce_metadata_value(raw_val: Any, spec: str) -> Any:
    if spec == "int":
        return int(raw_val or 0)
    if spec == "num_or_int":
        return _num_or_int(raw_val)
    if spec == "nullable_num_or_int":
        return None if raw_val is None else _num_or_int(raw_val)
    return raw_val


def _format_render_value(raw_val: Any, fmt_kind: str) -> Any:
    if fmt_kind == "fmt_num":
        return _fmt_num(raw_val)
    if fmt_kind == "na_or_num":
        return "N/A" if raw_val is None else _fmt_num(raw_val)
    if fmt_kind == "int":
        return int(raw_val or 0)
    return raw_val


def _build_source_sql(src: IngestionSourceConfig) -> str:
    select_sql = ", ".join(f"{expr} AS {alias}" for alias, expr in src.select_fields.items())
    parts = [f"SELECT {select_sql} FROM {src.from_clause}"]
    if src.where_clause:
        parts.append(f"WHERE {src.where_clause}")
    if src.group_by:
        parts.append(f"GROUP BY {src.group_by}")
    if src.order_by:
        parts.append(f"ORDER BY {src.order_by}")
    if src.limit:
        parts.append(f"LIMIT {int(src.limit)}")
    return " ".join(parts)


def extract_corpus_documents() -> list[dict[str, Any]]:
    """Extract normalized corpus documents from SQLite using tables/doc_types in active domain config."""
    cfg = get_domain_config()
    conn = get_connection()
    docs: list[dict[str, Any]] = []
    try:
        for src in cfg.ingestion_sources:
            if src.static_documents:
                for static_doc in src.static_documents:
                    docs.append(
                        {
                            "source_id": src.id,
                            "doc_key": static_doc["doc_key"],
                            "doc_type": src.doc_type,
                            "source_table": src.source_table,
                            "content": static_doc["content"],
                            "metadata": dict(static_doc.get("metadata") or {}),
                        }
                    )
                continue

            sql = _build_source_sql(src)
            rows = rows_to_dicts(conn.execute(sql).fetchall())
            for row in rows:
                render_ctx = dict(row)
                if src.margin_percent_expr:
                    base = float(row.get(src.margin_percent_expr["base"]) or 0)
                    cost = float(row.get(src.margin_percent_expr["cost"]) or 0)
                    render_ctx["margin_pct"] = int(round(((base - cost) / base) * 100)) if base > 0 else 0
                for field_name, fmt_kind in src.format_fields.items():
                    render_ctx[field_name] = _format_render_value(row.get(field_name), fmt_kind)

                metadata: dict[str, Any] = {}
                for meta_key, spec in src.metadata_fields.items():
                    if ":" in spec:
                        kind, col_name = spec.split(":", 1)
                    else:
                        kind, col_name = "str", spec
                    metadata[meta_key] = _coerce_metadata_value(row.get(col_name), kind)

                docs.append(
                    {
                        "source_id": src.id,
                        "doc_key": src.doc_key_template.format(**render_ctx),
                        "doc_type": src.doc_type,
                        "source_table": src.source_table,
                        "content": src.content_template.format(**render_ctx),
                        "metadata": metadata,
                    }
                )
    finally:
        conn.close()

    return docs
