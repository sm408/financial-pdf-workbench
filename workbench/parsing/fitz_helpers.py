"""Page geometry for the layout editor."""
import os

import pymupdf

from workbench.core import db
from workbench.parsing.pdf_parser import PDF_LOCK, guess_layout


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
            g = {"cols": mine.get("cols") or [], "rows": mine.get("rows") or []} if mine and not mine.get("delete") else guess_layout(pg, bb)
            out.append({"index": i, "bbox": bb, "cols": g["cols"], "rows": g["rows"], "manual": bool(mine), "detection": b.get("detection"),
                        "title": (b.get("meta") or {}).get("title") or "", "first": next((c for c in b["rows"][1] if c), "") if len(b["rows"]) > 1 else ""})
        deleted = [s["bbox"] for s in saved if s.get("delete")]
        return {"page": page, "width": pg.rect.width, "height": pg.rect.height, "tables": out, "deleted": deleted, "has_override": bool(saved)}


def guess(doc_id, page, bbox):
    """Guess table layout inside a user-drawn box on a page."""
    with PDF_LOCK:
        doc = pymupdf.open(os.path.join(db.FILES, doc_id + ".pdf"))
        return guess_layout(doc[page - 1], bbox)
