"""Quick before/after regression on the library.  python tools/regress.py [--max-pages 25] [--doc SUBSTR] [--workers 3]

Re-parses documents with the current engine *in-process* (no server, no queue) and compares, per document, the finance structure
built from the stored (old) result and from the new one: tables, statements found, validation checks passed / failed.
A document regresses when statements or passed checks drop, or failed checks rise.  Bigger documents are skipped by --max-pages.
"""
import argparse
import json
import os
import sqlite3
import sys
import time
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def summarize(res):
    from workbench.finance import structure
    d = structure.build(res, None, True, None)
    t = d["tables"]
    chk = d["summary"].get("checks") or {}
    return {"tables": len(t), "statements": sum(1 for x in t if x["statement"] != "table"), "pass": chk.get("pass", 0), "fail": chk.get("fail", 0)}


def one(args):
    from workbench.core import db
    from workbench.parsing.pdf_parser import parse_pdf
    doc_id, name = args
    old = json.load(open(os.path.join(db.RESULTS, doc_id + ".json"), encoding="utf-8"))
    t0 = time.time()
    new = parse_pdf(os.path.join(db.FILES, doc_id + ".pdf"))
    new.update(id=doc_id, filename=old.get("filename"))
    return name, summarize(old), summarize(new), time.time() - t0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-pages", type=int, default=25)
    ap.add_argument("--doc", default="")
    ap.add_argument("--workers", type=int, default=3)
    a = ap.parse_args()
    from workbench.core import db
    con = sqlite3.connect(os.path.join(db.DATA, "app.db"))
    rows = con.execute("select id, filename, pages from documents where status='done' and pages<=? and filename like ?", (a.max_pages, f"%{a.doc}%")).fetchall()
    seen, jobs = set(), []
    for i, fn, _ in rows:                                   # the same PDF stored twice is checked once
        if fn not in seen:
            seen.add(fn)
            jobs.append((i, fn))
    print(f"{len(jobs)} documents (<= {a.max_pages} pages)")
    bad = 0
    with ProcessPoolExecutor(a.workers) as ex:
        for name, o, n, secs in ex.map(one, jobs):
            reg = n["statements"] < o["statements"] or n["pass"] < o["pass"] or n["fail"] > o["fail"]
            bad += reg
            delta = lambda k: f"{o[k]}->{n[k]}" if o[k] != n[k] else str(n[k])
            print(f"{'REGRESS' if reg else 'ok     '} {name[:44]:44} tables {delta('tables'):>7} statements {delta('statements'):>6} pass {delta('pass'):>8} fail {delta('fail'):>6}  {secs:.0f}s")
    print(f"\n{bad} regression(s)" if bad else "\nno regressions")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
