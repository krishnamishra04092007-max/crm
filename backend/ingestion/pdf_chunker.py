"""Layout-aware, deterministic chunking for ExtractedDocument."""
from __future__ import annotations

import re
from typing import Any

from .chunker import compute_content_hash
from .pdf_extract import ExtractedDocument

PDF_TARGET_CHARS = 1200
PDF_HARD_CAP = 1800

_CLAUSE_BOUNDARY_RE = re.compile(r"(?m)(?=^(?:\d+(?:\.\d+)+\.?|\([a-z0-9]{1,3}\)|[a-z]\))\s+)")
_SENTENCE_END_RE = re.compile(r"(?<=[.!?])\s+")


def _section_prefix(section_path: str) -> str:
    return f"Section: {section_path or 'Document'}\n"


def _last_short_sentence(text: str, max_len: int = 180) -> str:
    parts = [p.strip() for p in _SENTENCE_END_RE.split(text.strip()) if p.strip()]
    if not parts:
        return ""
    last = parts[-1]
    if len(last) <= max_len:
        return last
    return ""


def _split_oversized_text(text: str, max_body_chars: int) -> list[str]:
    if len(text) <= max_body_chars:
        return [text]

    # Try splitting at legal clause boundaries first
    clause_parts = [p.strip() for p in _CLAUSE_BOUNDARY_RE.split(text) if p.strip()]
    if len(clause_parts) > 1:
        merged: list[str] = []
        buf = ""
        for cp in clause_parts:
            if len(cp) > max_body_chars:
                if buf:
                    merged.append(buf)
                    buf = ""
                merged.extend(_split_by_sentences_or_words(cp, max_body_chars))
            elif not buf:
                buf = cp
            elif len(buf) + 1 + len(cp) <= max_body_chars:
                buf = f"{buf}\n{cp}"
            else:
                merged.append(buf)
                buf = cp
        if buf:
            merged.append(buf)
        return merged

    return _split_by_sentences_or_words(text, max_body_chars)


def _split_by_sentences_or_words(text: str, max_body_chars: int) -> list[str]:
    sentences = [s.strip() for s in _SENTENCE_END_RE.split(text.strip()) if s.strip()]
    out: list[str] = []
    buf = ""
    for sent in sentences:
        if len(sent) > max_body_chars:
            if buf:
                out.append(buf)
                buf = ""
            # Hard word-level split as last resort
            words = sent.split()
            wbuf = ""
            for w in words:
                if not wbuf:
                    wbuf = w[:max_body_chars]
                elif len(wbuf) + 1 + len(w) <= max_body_chars:
                    wbuf = f"{wbuf} {w}"
                else:
                    out.append(wbuf)
                    wbuf = w[:max_body_chars]
            if wbuf:
                out.append(wbuf)
        elif not buf:
            buf = sent
        elif len(buf) + 1 + len(sent) <= max_body_chars:
            buf = f"{buf} {sent}"
        else:
            out.append(buf)
            buf = sent
    if buf:
        out.append(buf)
    return out


def _split_markdown_table(table_md: str, prefix_len: int, hard_cap: int) -> list[str]:
    max_body = max(200, hard_cap - prefix_len)
    if len(table_md) <= max_body:
        return [table_md]

    lines = [ln for ln in table_md.splitlines() if ln.strip()]
    if len(lines) <= 2:
        return [table_md]

    header_block = f"{lines[0]}\n{lines[1]}"
    data_rows = lines[2:]
    pieces: list[str] = []
    cur_rows: list[str] = []
    cur_len = len(header_block)

    for row in data_rows:
        added = len(row) + 1
        if cur_rows and cur_len + added > max_body:
            pieces.append(header_block + "\n" + "\n".join(cur_rows))
            cur_rows = [row]
            cur_len = len(header_block) + added
        else:
            cur_rows.append(row)
            cur_len += added
    if cur_rows:
        pieces.append(header_block + "\n" + "\n".join(cur_rows))
    return pieces


def chunk_extracted_document(
    doc: ExtractedDocument,
    *,
    target_chars: int = PDF_TARGET_CHARS,
    hard_cap: int = PDF_HARD_CAP,
) -> list[dict[str, Any]]:
    """Convert ExtractedDocument into deterministic, layout-aware chunk dicts."""
    chunks: list[dict[str, Any]] = []
    heading_stack: list[tuple[int, str]] = []

    buf_parts: list[str] = []
    buf_pages: list[int] = []
    buf_section = "Document"
    buf_overlap = ""

    def _current_section() -> str:
        return " > ".join(txt for _, txt in heading_stack) if heading_stack else "Document"

    def _emit_chunk(body: str, section_path: str, page_start: int, page_end: int, chunk_type: str) -> None:
        text = _section_prefix(section_path) + body.strip()
        chunks.append(
            {
                "chunk_index": len(chunks),
                "content": text,
                "content_hash": compute_content_hash(text),
                "page_start": page_start,
                "page_end": page_end,
                "section_path": section_path,
                "chunk_type": chunk_type,
            }
        )

    def _flush_text_buffer(*, keep_overlap: bool) -> None:
        nonlocal buf_parts, buf_pages, buf_overlap
        if not buf_parts:
            if not keep_overlap:
                buf_overlap = ""
            return
        prefix = _section_prefix(buf_section)
        max_body = max(200, hard_cap - len(prefix))
        joined = "\n\n".join(buf_parts).strip()
        pieces = _split_oversized_text(joined, max_body)
        p_start = min(buf_pages)
        p_end = max(buf_pages)
        for p in pieces:
            _emit_chunk(p, buf_section, p_start, p_end, "text")
        buf_overlap = _last_short_sentence(pieces[-1]) if keep_overlap else ""
        buf_parts = []
        buf_pages = []

    for page in doc.pages:
        for blk in page.blocks:
            if blk.type == "heading":
                lvl = blk.level or 3
                if lvl <= 2:
                    # Never cross a level-1 or level-2 heading boundary
                    _flush_text_buffer(keep_overlap=False)
                while heading_stack and heading_stack[-1][0] >= lvl:
                    heading_stack.pop()
                heading_stack.append((lvl, blk.text.strip()))
                new_section = _current_section()
                if not buf_parts:
                    buf_section = new_section
                else:
                    # Include subheading inline if within same level-1/2 section
                    if len(_section_prefix(buf_section)) + sum(len(x) + 2 for x in buf_parts) + len(blk.text) > target_chars:
                        _flush_text_buffer(keep_overlap=False)
                        buf_section = new_section
                    else:
                        buf_parts.append(blk.text.strip())
                        buf_pages.append(blk.page_number)
                continue

            if blk.type == "table":
                _flush_text_buffer(keep_overlap=False)
                sec = _current_section()
                prefix_len = len(_section_prefix(sec))
                for t_piece in _split_markdown_table(blk.text, prefix_len, hard_cap):
                    _emit_chunk(t_piece, sec, blk.page_number, blk.page_number, "table")
                continue

            # paragraph or list_item
            sec = _current_section()
            if not buf_parts:
                buf_section = sec
                if buf_overlap:
                    buf_parts.append(buf_overlap)
                    buf_pages.append(blk.page_number)
                    buf_overlap = ""

            candidate_text = blk.text.strip()
            if not candidate_text:
                continue

            # Split legal clauses if adding this block would exceed target_chars
            prefix_len = len(_section_prefix(buf_section))
            cur_len = prefix_len + sum(len(x) + 2 for x in buf_parts)
            if buf_parts and cur_len + len(candidate_text) > target_chars:
                _flush_text_buffer(keep_overlap=True)
                buf_section = sec
                if buf_overlap:
                    buf_parts.append(buf_overlap)
                    buf_pages.append(blk.page_number)
                    buf_overlap = ""

            buf_parts.append(candidate_text)
            buf_pages.append(blk.page_number)

    _flush_text_buffer(keep_overlap=False)
    return chunks
