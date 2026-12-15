"""Review endpoint: every scored region of a document, sortable and searchable, so weak spots can be fixed first."""

import json
import os

from fastapi import HTTPException, Query
from workbench.core import db
from workbench.parsing.pdf_parser import confidence

from .core import app
from .shared import _doc


def _preview(b):
    """One-line description of a region for the review list."""
    if b["type"] == "table":
        first = next((r[0] for r in b["rows"][1:] if r and str(r[0]).strip()), "")
        return f"{len(b['rows'])} × {len(b['header'])} · {' | '.join(map(str, b['header'][:4]))[:80]}" + (f" · {first[:40]}" if first else "")
    return (b.get("text") or "").replace("\n", " ")[:140]


@app.get("/api/docs/{doc_id}/review")
def review(doc_id: str, q: str = "", kind: str = "", band: str = "", min_conf: float = 0.0, max_conf: float = 1.0,
           sort: str = Query("conf", pattern="^(conf|page|kind)$"), desc: bool = False, limit: int = 500):
    """Scored regions of a document with filters (text search, kind, low/mid/high band, score range) and sorting.

    Also returns per-page scores so the UI can show which pages need attention.
    """
    d = _doc(doc_id)
    path = os.path.join(db.RESULTS, doc_id + ".json")
    if not os.path.exists(path):
        raise HTTPException(409, f"document is {d['status']} and has no parsed result yet")
    with open(path, encoding="utf-8") as f:
        res = confidence.ensure(json.load(f))
    ql, items = q.lower().strip(), []
    for p in res["pages"]:
        for b in p["blocks"]:
            c = b.get("conf")
            if c is None:
                continue
            kind_ = "table" if b["type"] == "table" else b.get("label", "text")
            hay = _preview(b) if not ql else (_preview(b) + " " + (b.get("text") or " ".join(" ".join(map(str, r)) for r in b.get("rows", []))) + " " + " ".join(b.get("conf_why", []))).lower()
            if (kind and kind_ != kind) or (band and confidence.level(c) != band) or not (min_conf <= c <= max_conf) or (ql and ql not in hay):
                continue
            items.append({"page": p["page"], "id": b["id"], "kind": kind_, "conf": c, "band": confidence.level(c), "why": b.get("conf_why", []), "preview": _preview(b), "ocr": p.get("ocr", False)})
    key = {"conf": lambda i: (i["conf"], i["page"]), "page": lambda i: (i["page"], i["id"]), "kind": lambda i: (i["kind"], i["conf"])}[sort]
    items.sort(key=key, reverse=desc)
    pages = [{"page": p["page"], "conf": p.get("conf"), "band": confidence.level(p.get("conf")), "ocr": p.get("ocr", False)} for p in res["pages"]]
    stats = res.get("stats", {})
    return {"confidence": stats.get("confidence"), "thresholds": {"low": confidence.LOW, "mid": confidence.MID}, "total": len(items), "items": items[:max(1, min(limit, 5000))], "pages": pages}
