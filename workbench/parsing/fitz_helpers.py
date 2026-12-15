"""Page geometry for the layout editor."""
import os

import pymupdf

from workbench.core import db
from workbench.parsing.pdf_parser import PDF_LOCK, guess_layout
from workbench.parsing.pdf_parser.page import _ocr_page


_OCR_VIEWS = {}      # (doc_id, page) -> OCR copy of a scanned page; OCR takes seconds, the layout editor asks many times


def _words_view(doc_id, page_no, pg):
    """(page whose text layer to analyse, k): the page itself, or for an image / scan its OCR copy (k times larger than the page)."""
    if len(pg.get_text().strip()) >= 20:
        return pg, 1.0
    key = (doc_id, page_no)
    if key not in _OCR_VIEWS:
        lang = (db.q("SELECT ocr_lang FROM documents WHERE id=?", (doc_id,)) or [{}])[0].get("ocr_lang") or "eng"
        if len(_OCR_VIEWS) > 6:
            _OCR_VIEWS.pop(next(iter(_OCR_VIEWS)))
        _OCR_VIEWS[key] = _ocr_page(pg, lang)
    o = _OCR_VIEWS[key]
    return o[0], o[0].rect.width / pg.rect.width


def _guess_any(doc_id, page_no, pg, bbox):
    """guess_layout on the page's text, or on its OCR copy (coordinates scaled in and out) for images and scans."""
    view, k = _words_view(doc_id, page_no, pg)
    g = guess_layout(view, [v * k for v in bbox])
    return {"cols": [round(c / k, 1) for c in g["cols"]], "rows": [round(r / k, 1) for r in g["rows"]]}


def layout(doc_id, page, parsed_page, spec):
    """Tables of one parsed page with column / row lines (saved drawing if any, else guessed)."""
    saved = (spec or {}).get("tables") or []
    with PDF_LOCK:
        doc = pymupdf.open(os.path.join(db.FILES, doc_id + ".pdf"))
        pg = doc[page - 1]
        out = []
        boxes = [b for b in parsed_page["blocks"] if b["type"] == "table"]
        for i, b in enumerate(boxes):
            bb = b["bbox"]
            mine = next((s for s in saved if max(abs(a - c) for a, c in zip(s["bbox"], bb)) <= 6), None)
            g = {"cols": mine.get("cols") or [], "rows": mine.get("rows") or []} if mine and not mine.get("delete") else _guess_any(doc_id, page, pg, bb)
            out.append({"index": i, "bbox": bb, "cols": g["cols"], "rows": g["rows"], "manual": bool(mine), "detection": b.get("detection"),
                        "title": (b.get("meta") or {}).get("title") or "", "first": next((c for c in b["rows"][1] if c), "") if len(b["rows"]) > 1 else ""})
        deleted = [s["bbox"] for s in saved if s.get("delete")]
        return {"page": page, "width": pg.rect.width, "height": pg.rect.height, "tables": out, "deleted": deleted, "has_override": bool(saved)}


def guess(doc_id, page, bbox):
    """Guess table layout inside a user-drawn box on a page."""
    with PDF_LOCK:
        doc = pymupdf.open(os.path.join(db.FILES, doc_id + ".pdf"))
        return _guess_any(doc_id, page, doc[page - 1], bbox)
