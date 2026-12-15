"""Second opinion for tables that fail validation: run Docling (TableFormer, fast mode) on just those pages and compare figures with ours.

Docling lives in the benchmark virtualenv (.venv) because of its size; it is run there in a subprocess (bench/run_engine.py), never inside the server.
run(doc_id, pages) is a background job; status(doc_id) reports progress and the comparison:
  per page: our tables vs Docling's tables, figures only we have, figures only Docling has, agreement (share of shared figures).
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time

from workbench.core import db

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
VENV_PY = os.path.join(ROOT, ".venv", "Scripts", "python.exe") if os.name == "nt" else os.path.join(ROOT, ".venv", "bin", "python")
JOBS = {}
NUM = re.compile(r"\(?-?\d[\d.,]*\d\)?|\d")


def available():
    """True if the second-opinion engine's environment is installed."""
    return os.path.exists(VENV_PY)


def figures(rows):
    """Multiset of digit strings (separators and signs stripped) of every figure with 3+ digits."""
    out = {}
    for r in rows:
        for c in r[1:] if len(r) > 1 else []:
            for m in NUM.findall(str(c)):
                d = re.sub(r"\D", "", m)
                if len(d) >= 3 and not re.fullmatch(r"(19|20)\d{2}", d):
                    out[d] = out.get(d, 0) + 1
    return out


def compare(ours, theirs):
    """Compare our table figures with the second engine's; returns agreement stats."""
    a, b = figures(ours), figures(theirs)
    shared = sum(min(a[k], b[k]) for k in a if k in b)
    ta, tb = sum(a.values()), sum(b.values())
    return {"ours": ta, "theirs": tb, "shared": shared, "agreement": round(shared / max(ta, tb), 3) if max(ta, tb) else None,
            "only_ours": sorted(k for k in a if k not in b)[:12], "only_theirs": sorted(k for k in b if k not in a)[:12]}


def weak_pages(structured, limit=8):
    """Pages of tables with failed checks / unlabeled rows, worst first."""
    score = {}
    for t in structured["tables"]:
        bad = (t.get("quality") or {}).get("checks_failed") or 0
        bad += sum(1 for r in t["rows"] if r.get("unlabeled"))
        if bad:
            for p in t.get("pages") or [t.get("page")]:
                score[p] = score.get(p, 0) + bad
    return [p for p, _ in sorted(score.items(), key=lambda x: -x[1])[:limit]]


def status(doc_id):
    """Status of the second-opinion job for a document."""
    return JOBS.get(doc_id) or {"state": "none", "available": available()}


def run(doc_id, pages, structured):
    """Start a second-opinion run on the given pages in the background."""
    j = JOBS.get(doc_id)
    if j and j["state"] == "running":
        return j
    if not available():
        JOBS[doc_id] = {"state": "error", "error": "Docling is not installed (.venv missing) — it is optional and only used for second opinions.", "available": False}
        return JOBS[doc_id]
    JOBS[doc_id] = job = {"state": "running", "pages": pages, "started": time.time(), "available": True, "results": []}
    threading.Thread(target=_work, args=(doc_id, pages, structured, job), daemon=True).start()
    return job


def _work(doc_id, pages, structured, job):
    import pymupdf
    try:
        src = os.path.join(db.FILES, doc_id + ".pdf")
        with tempfile.TemporaryDirectory() as tmp:
            part, out = os.path.join(tmp, "part.pdf"), os.path.join(tmp, "out.json")
            d = pymupdf.open(src)
            keep = sorted({p for p in pages if 1 <= p <= len(d)})
            n = pymupdf.open()
            for p in keep:
                n.insert_pdf(d, from_page=p - 1, to_page=p - 1)
            n.save(part)
            r = subprocess.run([VENV_PY, os.path.join(ROOT, "bench", "run_engine.py"), "docling-fast", part, out], capture_output=True, text=True, timeout=1800)
            if r.returncode or not os.path.exists(out):
                raise RuntimeError((r.stderr or r.stdout)[-400:])
            res = json.load(open(out, encoding="utf-8"))
        theirs = {}
        for t in res["tables"]:
            if t.get("page"):
                theirs.setdefault(keep[t["page"] - 1], []).append(t["rows"])
        for p in keep:
            ours = [t for t in structured["tables"] if p in (t.get("pages") or [t.get("page")])]
            flat_theirs = [r for rows in theirs.get(p, []) for r in rows]
            flat_ours = [[r["label"]] + [format(v, ".12g") for v in r["values"].values()] for t in ours for r in t["rows"]]
            job["results"].append({"page": p, "our_tables": [t["table_id"] for t in ours], "their_tables": len(theirs.get(p, [])),
                                   "docling": theirs.get(p, []), **compare(flat_ours, flat_theirs)})
        job.update(state="done", seconds=round(time.time() - job["started"], 1), engine_metrics=res.get("metrics"))
        db.log(f"Second opinion finished for {len(keep)} page(s)", "info", "event", doc_id)
    except Exception as e:
        job.update(state="error", error=str(e)[:400])
        db.log(f"Second opinion failed: {e}", "warn", "event", doc_id)
