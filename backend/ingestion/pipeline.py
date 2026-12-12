"""Ingestion orchestration: database -> ingestion PEP -> chunker -> embedder -> rag_chunks."""
from __future__ import annotations

import argparse
import json
import os
from typing import Any

from ..audit.logger import log_audit_event
from ..llm.embedder import EMBED_MODEL
from ..policy.pep.ingestion import enforce_ingestion_documents
from ..vectorstore.sqlite_store import diff_rag_chunks, fetch_existing_rag_chunks, upsert_rag_chunks
from .chunker import DEFAULT_CHUNK_OVERLAP, DEFAULT_CHUNK_SIZE, chunk_documents
from .loader import extract_corpus_documents


def run_ingestion(
    *,
    role: str = "manager",
    dry_run: bool = False,
    force_embed: bool = False,
    batch_size: int = 32,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_CHUNK_OVERLAP,
    operator_id: str | None = None,
) -> dict[str, Any]:
    """Run SQLite RAG ingestion pipeline safely and idempotently."""
    raw_docs = extract_corpus_documents()
    tagged_docs = enforce_ingestion_documents(
        role,
        raw_docs,
        operator_id=operator_id,
        audit=not dry_run,
    )
    candidate_chunks = chunk_documents(tagged_docs, chunk_size=chunk_size, overlap=overlap)
    existing_rows = fetch_existing_rag_chunks()
    diff_report = diff_rag_chunks(candidate_chunks, existing_rows)

    if dry_run:
        return {
            "dry_run": True,
            "embed_model": EMBED_MODEL,
            "total_chunks": len(candidate_chunks),
            "embedded_now": 0,
            "skipped_unchanged": diff_report["totals"]["keep"],
            **diff_report,
        }

    upsert_result = upsert_rag_chunks(
        candidate_chunks,
        force_embed=force_embed,
        batch_size=batch_size,
    )
    log_audit_event(
        role=role,
        action="rag_ingest_complete",
        resource="rag_chunks",
        decision="ALLOW",
        reason=(
            f"Ingested {upsert_result['total_chunks']} chunks "
            f"(added={upsert_result['added']}, updated_content={upsert_result['updated_content']}, "
            f"updated_metadata={upsert_result['updated_metadata_only']}, embedded={upsert_result['embedded_now']})"
        ),
        request_detail=f"operator={operator_id or ''}; force_embed={force_embed}",
        result_count=upsert_result["total_chunks"],
    )
    return {
        "dry_run": False,
        **diff_report,
        **upsert_result,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SQLite RAG ingestion pipeline (Ported from v1 rag.py)")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="Compute diff per doc_type without writing to SQLite")
    mode.add_argument("--run", action="store_true", help="Run ingestion and upsert chunks into SQLite rag_chunks")
    parser.add_argument("--force", action="store_true", help="Re-embed all candidate chunks even if content_hash matches")
    parser.add_argument("--db", default="", help="Optional SQLite DB path override (defaults to CRM_DB_PATH or configured DB)")
    args = parser.parse_args(argv)

    if args.db:
        os.environ["CRM_DB_PATH"] = args.db

    report = run_ingestion(
        role="manager",
        dry_run=args.dry_run,
        force_embed=args.force,
        operator_id="cli",
    )
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
