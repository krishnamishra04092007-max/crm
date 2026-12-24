"""Layout-aware PDF text and table extraction using PyMuPDF (AGPL-licensed)."""
from __future__ import annotations

import concurrent.futures
import os
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pymupdf

DEFAULT_PDF_MAX_BYTES = 26_214_400  # 25 MiB
DEFAULT_PDF_MAX_PAGES = 200
DEFAULT_PDF_EXTRACT_TIMEOUT_SECONDS = 60.0

_PAGE_NUM_RE = re.compile(
    r"^(?:page\s+\d+(?:\s+of\s+\d+)?|\d+\s*/\s*\d+|-\s*\d+\s*-|\d{1,4})$",
    re.I,
)
_LIST_ITEM_RE = re.compile(r"^(?:[•\-\*–—]\s+|\([a-z0-9]{1,3}\)\s+|[a-z0-9]{1,3}\)\s+)", re.I)


def get_pdf_max_bytes() -> int:
    return max(1024, int(os.getenv("PDF_MAX_BYTES", str(DEFAULT_PDF_MAX_BYTES))))


def get_pdf_max_pages() -> int:
    return max(1, int(os.getenv("PDF_MAX_PAGES", str(DEFAULT_PDF_MAX_PAGES))))


def get_pdf_extract_timeout_seconds() -> float:
    return max(1.0, float(os.getenv("PDF_EXTRACT_TIMEOUT_SECONDS", str(DEFAULT_PDF_EXTRACT_TIMEOUT_SECONDS))))


def is_pdf_ocr_enabled() -> bool:
    return os.getenv("PDF_OCR_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class Block:
    type: str  # "heading" | "paragraph" | "table" | "list_item"
    text: str
    page_number: int
    level: int | None = None


@dataclass
class PageBlocks:
    page_number: int
    blocks: list[Block] = field(default_factory=list)


@dataclass
class ExtractedDocument:
    pages: list[PageBlocks]
    page_count: int
    needs_ocr_pages: list[int] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _normalize_margin_text(text: str) -> str:
    s = re.sub(r"\s+", " ", (text or "").strip().lower())
    return re.sub(r"\d+", "#", s)


def _bbox_overlaps(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    ix0, iy0 = max(ax0, bx0), max(ay0, by0)
    ix1, iy1 = min(ax1, bx1), min(ay1, by1)
    if ix1 <= ix0 or iy1 <= iy0:
        return False
    inter = (ix1 - ix0) * (iy1 - iy0)
    area_a = max((ax1 - ax0) * (ay1 - ay0), 1e-6)
    return (inter / area_a) >= 0.45


def _table_to_markdown(rows: list[list[Any]]) -> str:
    cleaned_rows: list[list[str]] = []
    for r in rows:
        cells = [re.sub(r"\s+", " ", str(c or "").replace("\n", " ")).strip() for c in r]
        if any(cells):
            cleaned_rows.append(cells)
    if not cleaned_rows:
        return ""
    width = max(len(r) for r in cleaned_rows)
    padded = [r + [""] * (width - len(r)) for r in cleaned_rows]
    header = "| " + " | ".join(padded[0]) + " |"
    sep = "| " + " | ".join("---" for _ in range(width)) + " |"
    body = ["| " + " | ".join(r) + " |" for r in padded[1:]]
    return "\n".join([header, sep, *body])


def _extract_pdf_sync(data: bytes, *, max_pages: int, ocr_enabled: bool) -> ExtractedDocument:
    doc = pymupdf.open(stream=data, filetype="pdf")
    try:
        if doc.is_encrypted or doc.needs_pass:
            raise ValueError("Encrypted or password-protected PDFs are not supported.")
        page_count = doc.page_count
        if page_count <= 0:
            raise ValueError("PDF contains no pages.")
        if page_count > max_pages:
            raise ValueError(f"PDF exceeds maximum page limit ({page_count} > {max_pages} pages).")

        # First pass: collect table bboxes, text spans, font sizes, and margin candidates
        raw_pages: list[dict[str, Any]] = []
        size_counts: Counter[float] = Counter()
        margin_counts: Counter[str] = Counter()

        for page_idx in range(page_count):
            page = doc[page_idx]
            page_num = page_idx + 1
            page_rect = page.rect
            page_h = max(float(page_rect.height), 1.0)

            table_items: list[tuple[tuple[float, float, float, float], str]] = []
            try:
                tf = page.find_tables()
                for tbl in getattr(tf, "tables", []) or []:
                    md = _table_to_markdown(tbl.extract() or [])
                    if md:
                        bbox = tuple(float(v) for v in tbl.bbox)
                        table_items.append((bbox, md))  # type: ignore[arg-type]
            except Exception:
                table_items = []

            text_dict = page.get_text("dict") or {}
            text_blocks: list[dict[str, Any]] = []
            for blk in text_dict.get("blocks", []):
                if blk.get("type", 0) != 0:
                    continue
                bbox = tuple(float(v) for v in blk.get("bbox", (0, 0, 0, 0)))
                if any(_bbox_overlaps(bbox, tb_bbox) for tb_bbox, _ in table_items):
                    continue
                lines_text: list[str] = []
                span_sizes: list[tuple[float, int, bool]] = []
                for line in blk.get("lines", []):
                    line_parts: list[str] = []
                    for sp in line.get("spans", []):
                        stext = sp.get("text", "")
                        if not stext.strip():
                            if stext:
                                line_parts.append(stext)
                            continue
                        sz = round(float(sp.get("size", 11.0)), 1)
                        flags = int(sp.get("flags", 0))
                        font_name = str(sp.get("font", "")).lower()
                        is_bold = bool(flags & 16) or ("bold" in font_name)
                        span_sizes.append((sz, len(stext.strip()), is_bold))
                        size_counts[sz] += len(stext.strip())
                        line_parts.append(stext)
                    joined = "".join(line_parts).strip()
                    if joined:
                        lines_text.append(joined)
                full_text = "\n".join(lines_text).strip()
                if not full_text:
                    continue

                is_margin = (bbox[1] <= page_h * 0.12) or (bbox[3] >= page_h * 0.88)
                if is_margin and len(full_text) <= 120:
                    norm = _normalize_margin_text(full_text)
                    if norm:
                        margin_counts[norm] += 1

                text_blocks.append(
                    {
                        "bbox": bbox,
                        "text": full_text,
                        "spans": span_sizes,
                        "is_margin": is_margin,
                    }
                )

            raw_pages.append(
                {
                    "page_number": page_num,
                    "page_obj": page,
                    "tables": table_items,
                    "text_blocks": text_blocks,
                    "has_images": bool(page.get_images(full=False)),
                }
            )

        body_size = size_counts.most_common(1)[0][0] if size_counts else 11.0
        repeat_threshold = max(2, int(page_count * 0.6))
        repeated_margins = {
            k for k, cnt in margin_counts.items() if page_count >= 3 and cnt >= repeat_threshold
        }

        pages_out: list[PageBlocks] = []
        needs_ocr_pages: list[int] = []
        warnings: list[str] = []

        for rp in raw_pages:
            page_num = rp["page_number"]
            page_obj = rp["page_obj"]
            items_with_pos: list[tuple[float, float, Block]] = []

            for tb_bbox, md in rp["tables"]:
                items_with_pos.append(
                    (
                        tb_bbox[1],
                        tb_bbox[0],
                        Block(type="table", text=md, page_number=page_num, level=None),
                    )
                )

            non_margin_chars = 0
            for tb in rp["text_blocks"]:
                txt = tb["text"]
                if tb["is_margin"] and len(txt) <= 120:
                    if _PAGE_NUM_RE.match(txt.strip()):
                        continue
                    if _normalize_margin_text(txt) in repeated_margins:
                        continue

                non_margin_chars += len(txt.strip())
                spans = tb["spans"]
                total_chars = sum(c for _, c, _ in spans) or 1
                avg_sz = sum(sz * c for sz, c, _ in spans) / total_chars if spans else body_size
                bold_chars = sum(c for _, c, b in spans if b)
                mostly_bold = (bold_chars / total_chars) >= 0.7

                single_line = "\n" not in txt
                level: int | None = None
                if avg_sz >= body_size * 1.45:
                    level = 1
                elif avg_sz >= body_size * 1.22:
                    level = 2
                elif avg_sz >= body_size * 1.08 or (
                    mostly_bold and single_line and len(txt) <= 100 and not txt.endswith(".")
                ):
                    level = 3

                if level is not None:
                    blk = Block(type="heading", text=re.sub(r"\s+", " ", txt).strip(), page_number=page_num, level=level)
                elif _LIST_ITEM_RE.match(txt):
                    blk = Block(type="list_item", text=txt, page_number=page_num, level=None)
                else:
                    blk = Block(type="paragraph", text=txt, page_number=page_num, level=None)

                bbox = tb["bbox"]
                items_with_pos.append((bbox[1], bbox[0], blk))

            # Detect scanned (image-only) pages
            if non_margin_chars < 25 and not rp["tables"] and rp["has_images"]:
                ocr_ok = False
                if ocr_enabled:
                    try:
                        tp = page_obj.get_textpage_ocr(flags=0, full=True)
                        ocr_text = (page_obj.get_text("text", textpage=tp) or "").strip()
                        if len(ocr_text) >= 25:
                            for para in re.split(r"\n{2,}", ocr_text):
                                cleaned = para.strip()
                                if cleaned:
                                    items_with_pos.append(
                                        (0.0, 0.0, Block(type="paragraph", text=cleaned, page_number=page_num))
                                    )
                            ocr_ok = True
                    except Exception as exc:
                        warnings.append(f"OCR unavailable or failed on page {page_num}: {type(exc).__name__}.")
                if not ocr_ok:
                    needs_ocr_pages.append(page_num)
                    warnings.append(f"Page {page_num} appears scanned (image-only) and requires OCR.")

            items_with_pos.sort(key=lambda it: (round(it[0], 1), round(it[1], 1)))
            pages_out.append(PageBlocks(page_number=page_num, blocks=[it[2] for it in items_with_pos]))

        return ExtractedDocument(
            pages=pages_out,
            page_count=page_count,
            needs_ocr_pages=needs_ocr_pages,
            warnings=warnings,
        )
    finally:
        doc.close()


def extract_pdf(path_or_bytes: str | Path | bytes | bytearray) -> ExtractedDocument:
    """Safely extract structured blocks from an untrusted PDF within size, page, and timeout limits."""
    max_bytes = get_pdf_max_bytes()
    max_pages = get_pdf_max_pages()
    timeout_s = get_pdf_extract_timeout_seconds()
    ocr_enabled = is_pdf_ocr_enabled()

    if isinstance(path_or_bytes, (str, Path)):
        p = Path(path_or_bytes)
        if not p.exists() or not p.is_file():
            raise FileNotFoundError(f"PDF file not found: {p}")
        size = p.stat().st_size
        if size > max_bytes:
            raise ValueError(f"PDF exceeds maximum size limit ({size} > {max_bytes} bytes).")
        data = p.read_bytes()
    elif isinstance(path_or_bytes, (bytes, bytearray)):
        data = bytes(path_or_bytes)
    else:
        raise TypeError("extract_pdf expects a file path or bytes.")

    if len(data) > max_bytes:
        raise ValueError(f"PDF exceeds maximum size limit ({len(data)} > {max_bytes} bytes).")
    if not data.startswith(b"%PDF"):
        raise ValueError("Invalid PDF: magic bytes do not start with %PDF.")

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(_extract_pdf_sync, data, max_pages=max_pages, ocr_enabled=ocr_enabled)
        try:
            return future.result(timeout=timeout_s)
        except concurrent.futures.TimeoutError as exc:
            raise TimeoutError(f"PDF extraction timed out after {timeout_s}s.") from exc
