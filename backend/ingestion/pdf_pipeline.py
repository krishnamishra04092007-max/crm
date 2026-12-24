"""User-uploaded PDF ingestion, deduplication, batch embedding, ACL listing, and deletion."""
from __future__ import annotations

import hashlib
import json
import os
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from ..audit.logger import log_audit_event
from ..db.client import get_connection, rows_to_dicts
from ..domain import get_domain_config
from ..policy.pdp import evaluate_ingestion_document
from ..policy.pep.ingestion import authorize_pdf_upload, tag_document_access
from ..query.cache import clear_all_caches
from ..vectorstore.sqlite_store import (
    _bump_index_version,
    clear_embedding_cache,
    ensure_rag_indexes,
    get_tenant_id,
    upsert_rag_chunks,
)
from .pdf_chunker import chunk_extracted_document
from .pdf_extract import extract_pdf


def get_pdf_embed_batch_size() -> int:
    return max(1, int(os.getenv("PDF_EMBED_BATCH_SIZE", "32")))


def _build_default_acl(owner_role: str, extra_roles: list[str] | None) -> str:
    cfg = get_domain_config()
    valid = set(cfg.roles)
    highest_role = cfg.roles[-1]
    ordered: list[str] = []
    for r in [highest_role, *(extra_roles or [])]:
        norm = str(r or "").strip().lower()
        if norm in valid and norm not in ordered:
            ordered.append(norm)
    return ",".join(ordered)


def ingest_pdf(
    file_bytes: bytes,
    filename: str,
    *,
    role: str,
    operator_id: str,
    acl_extra_roles: list[str] | None = None,
    progress_callback: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Ingest an untrusted PDF for an authenticated user with per-tenant, per-owner dedupe and ACL."""
    op_id = (operator_id or "").strip()
    if not op_id:
        raise ValueError("operator_id is required for PDF ingestion.")
    if not isinstance(file_bytes, (bytes, bytearray)):
        raise TypeError("file_bytes must be bytes.")
    raw_bytes = bytes(file_bytes)
    safe_filename = os.path.basename(filename or "uploaded.pdf").strip() or "uploaded.pdf"

    norm_role = authorize_pdf_upload(role, safe_filename, len(raw_bytes), operator_id=op_id, audit=True)
    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    tenant_id = get_tenant_id()
    acl_roles_str = _build_default_acl(norm_role, acl_extra_roles)

    conn = get_connection()
    try:
        ensure_rag_indexes(conn)
        existing = conn.execute(
            """
            SELECT doc_id, filename, status, chunk_count, page_count
            FROM uploaded_documents
            WHERE tenant_id = ? AND owner_operator_id = ? AND sha256 = ?
            """,
            (tenant_id, op_id, sha256),
        ).fetchone()
        if existing is not None and existing["status"] in ("ready", "needs_ocr"):
            doc_id = str(existing["doc_id"])
            return {
                "doc_id": doc_id,
                "doc_key": f"upload:{doc_id}",
                "filename": str(existing["filename"]),
                "sha256": sha256,
                "status": str(existing["status"]),
                "duplicate": True,
                "chunk_count": int(existing["chunk_count"]),
                "page_count": int(existing["page_count"]),
                "needs_ocr_pages": [],
                "warnings": [],
            }

        doc_id = str(existing["doc_id"]) if existing is not None else uuid.uuid4().hex[:16]
        now_iso = datetime.now(timezone.utc).isoformat()
        if existing is None:
            conn.execute(
                """
                INSERT INTO uploaded_documents
                    (doc_id, tenant_id, owner_operator_id, owner_role, filename, sha256, byte_size, status, acl_roles, uploaded_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'extracting', ?, ?, ?)
                """,
                (doc_id, tenant_id, op_id, norm_role, safe_filename, sha256, len(raw_bytes), acl_roles_str, now_iso, now_iso),
            )
        else:
            conn.execute(
                """
                UPDATE uploaded_documents
                SET status = 'extracting', error = '', acl_roles = ?, updated_at = ?
                WHERE doc_id = ?
                """,
                (acl_roles_str, now_iso, doc_id),
            )
        conn.commit()
    finally:
        conn.close()

    if progress_callback:
        progress_callback({"status": "extracting", "doc_id": doc_id})

    doc_key = f"upload:{doc_id}"
    try:
        extracted = extract_pdf(raw_bytes)
        chunk_dicts = chunk_extracted_document(extracted)

        if extracted.needs_ocr_pages and not chunk_dicts:
            conn = get_connection()
            try:
                conn.execute(
                    """
                    UPDATE uploaded_documents
                    SET status = 'needs_ocr', page_count = ?, chunk_count = 0, error = ?, updated_at = ?
                    WHERE doc_id = ?
                    """,
                    (
                        extracted.page_count,
                        "; ".join(extracted.warnings)[:500],
                        datetime.now(timezone.utc).isoformat(),
                        doc_id,
                    ),
                )
                conn.commit()
            finally:
                conn.close()
            return {
                "doc_id": doc_id,
                "doc_key": doc_key,
                "filename": safe_filename,
                "sha256": sha256,
                "status": "needs_ocr",
                "duplicate": False,
                "chunk_count": 0,
                "page_count": extracted.page_count,
                "needs_ocr_pages": extracted.needs_ocr_pages,
                "warnings": extracted.warnings,
            }

        pdp_decision = evaluate_ingestion_document(norm_role, "uploaded_pdf", "uploaded_documents")
        if not pdp_decision.allowed:
            raise PermissionError(pdp_decision.reason)

        access_meta = tag_document_access("uploaded_pdf", "uploaded_documents")
        uploaded_at = datetime.now(timezone.utc).isoformat()

        candidate_chunks: list[dict[str, Any]] = []
        for ch in chunk_dicts:
            meta = {
                "doc_id": doc_id,
                "filename": safe_filename,
                "sha256": sha256,
                "page_start": ch["page_start"],
                "page_end": ch["page_end"],
                "section_path": ch["section_path"],
                "chunk_type": ch["chunk_type"],
                "tenant_id": tenant_id,
                "owner_operator_id": op_id,
                "acl_roles": acl_roles_str,
                "uploaded_at": uploaded_at,
                "access": access_meta,
            }
            candidate_chunks.append(
                {
                    "doc_key": doc_key,
                    "doc_type": "uploaded_pdf",
                    "source_table": "uploaded_documents",
                    "chunk_index": ch["chunk_index"],
                    "content": ch["content"],
                    "content_hash": ch["content_hash"],
                    "metadata_json": json.dumps(meta, separators=(",", ":"), sort_keys=True),
                    "tenant_id": tenant_id,
                    "acl_roles": acl_roles_str,
                    "owner_operator_id": op_id,
                }
            )

        batch_size = get_pdf_embed_batch_size()
        total_chunks = len(candidate_chunks)
        if progress_callback:
            progress_callback({"status": "embedding", "doc_id": doc_id, "chunks_done": 0, "total": total_chunks})

        conn = get_connection()
        try:
            conn.execute(
                "UPDATE uploaded_documents SET status = 'embedding', page_count = ?, updated_at = ? WHERE doc_id = ?",
                (extracted.page_count, datetime.now(timezone.utc).isoformat(), doc_id),
            )
            conn.commit()
        finally:
            conn.close()

        upsert_result = upsert_rag_chunks(candidate_chunks, batch_size=batch_size)

        if progress_callback:
            progress_callback({"status": "embedding", "doc_id": doc_id, "chunks_done": total_chunks, "total": total_chunks})

        conn = get_connection()
        try:
            conn.execute(
                """
                UPDATE uploaded_documents
                SET status = 'ready', page_count = ?, chunk_count = ?, error = '', updated_at = ?
                WHERE doc_id = ?
                """,
                (extracted.page_count, total_chunks, datetime.now(timezone.utc).isoformat(), doc_id),
            )
            _bump_index_version(conn)
            conn.commit()
        finally:
            conn.close()

        clear_embedding_cache()
        clear_all_caches()
        log_audit_event(
            role=norm_role,
            action="pdf_ingest_complete",
            resource=doc_key,
            decision="ALLOW",
            reason=f"Ingested PDF '{safe_filename}' ({total_chunks} chunks, {extracted.page_count} pages).",
            request_detail=f"doc_id={doc_id}; operator={op_id}",
            result_count=total_chunks,
        )
        return {
            "doc_id": doc_id,
            "doc_key": doc_key,
            "filename": safe_filename,
            "sha256": sha256,
            "status": "ready",
            "duplicate": False,
            "chunk_count": total_chunks,
            "page_count": extracted.page_count,
            "needs_ocr_pages": extracted.needs_ocr_pages,
            "warnings": extracted.warnings,
            "embedded_now": upsert_result.get("embedded_now", 0),
        }
    except Exception as exc:
        conn = get_connection()
        try:
            conn.execute("DELETE FROM rag_chunks WHERE doc_key = ? AND tenant_id = ?", (doc_key, tenant_id))
            conn.execute(
                "UPDATE uploaded_documents SET status = 'failed', chunk_count = 0, error = ?, updated_at = ? WHERE doc_id = ?",
                (f"{type(exc).__name__}: {str(exc)[:300]}", datetime.now(timezone.utc).isoformat(), doc_id),
            )
            conn.commit()
        finally:
            conn.close()
        raise


def delete_uploaded_document(doc_id: str, *, role: str, operator_id: str | None = None) -> dict[str, Any]:
    """Delete an uploaded PDF and its chunks if caller is owner or highest role."""
    cfg = get_domain_config()
    norm_role = (role or "").strip().lower()
    if norm_role not in cfg.roles:
        raise PermissionError(f"Unknown role '{role}'.")
    highest_role = cfg.roles[-1]
    op_id = (operator_id or "").strip()
    tenant_id = get_tenant_id()

    conn = get_connection()
    try:
        ensure_rag_indexes(conn)
        row = conn.execute(
            "SELECT doc_id, owner_operator_id, filename FROM uploaded_documents WHERE doc_id = ? AND tenant_id = ?",
            (doc_id, tenant_id),
        ).fetchone()
        if row is None:
            raise FileNotFoundError(f"Uploaded document '{doc_id}' not found.")

        is_owner = bool(op_id and str(row["owner_operator_id"]) == op_id)
        if not is_owner and norm_role != highest_role:
            log_audit_event(
                role=norm_role,
                action="pdf_delete",
                resource=f"upload:{doc_id}",
                decision="DENY",
                reason=f"Role '{norm_role}' cannot delete document owned by another operator.",
                request_detail=f"doc_id={doc_id}; operator={op_id}",
                result_count=0,
            )
            raise PermissionError("Only the document owner or highest role may delete this document.")

        doc_key = f"upload:{doc_id}"
        cur = conn.execute("DELETE FROM rag_chunks WHERE doc_key = ? AND tenant_id = ?", (doc_key, tenant_id))
        deleted_chunks = int(cur.rowcount or 0)
        conn.execute("DELETE FROM uploaded_documents WHERE doc_id = ? AND tenant_id = ?", (doc_id, tenant_id))
        _bump_index_version(conn)
        conn.commit()
    finally:
        conn.close()

    clear_embedding_cache()
    clear_all_caches()
    log_audit_event(
        role=norm_role,
        action="pdf_delete",
        resource=f"upload:{doc_id}",
        decision="ALLOW",
        reason=f"Deleted uploaded PDF '{doc_id}' ({deleted_chunks} chunks).",
        request_detail=f"doc_id={doc_id}; operator={op_id}",
        result_count=deleted_chunks,
    )
    return {"deleted": True, "doc_id": doc_id, "deleted_chunks": deleted_chunks}


def list_uploaded_documents(role: str, operator_id: str | None = None) -> list[dict[str, Any]]:
    """Return uploaded documents in the current tenant visible to (role, operator_id)."""
    cfg = get_domain_config()
    norm_role = (role or "").strip().lower()
    if norm_role not in cfg.roles:
        return []
    op_id = (operator_id or "").strip()
    tenant_id = get_tenant_id()

    conn = get_connection()
    try:
        ensure_rag_indexes(conn)
        acl_parts = ["COALESCE(acl_roles, '') = ''", "',' || acl_roles || ',' LIKE ?"]
        params: list[Any] = [tenant_id, f"%,{norm_role},%"]
        if op_id:
            acl_parts.append("owner_operator_id = ?")
            params.append(op_id)
        rows = rows_to_dicts(
            conn.execute(
                f"""
                SELECT doc_id, tenant_id, owner_operator_id, owner_role, filename, sha256,
                       byte_size, page_count, status, error, chunk_count, acl_roles, uploaded_at, updated_at
                FROM uploaded_documents
                WHERE tenant_id = ? AND ({' OR '.join(acl_parts)})
                ORDER BY uploaded_at DESC, doc_id ASC
                """,
                params,
            ).fetchall()
        )
        return rows
    finally:
        conn.close()
