"""Find table-extraction misses fast.  python tools/table_audit.py [--reparse] [--top N] [--doc SUBSTR]

Scans stored parse results (data/results/*.json) for defect patterns, ranks pages by severity, and with --reparse re-parses only
the flagged pages with the *current* engine so a fix can be judged in seconds instead of re-parsing whole documents.
"""
import argparse
import collections
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FIG = re.compile(r"^[(+\-−]?\d[\d,. ]*[)%x*]*$")


def defects(b):
    """Heuristic defect tags for one parsed table block."""
    rows = b["rows"]
    if len(rows) < 2:
        return []
    h, body, n = rows[0], rows[1:], len(rows[0])
    out = []
    norm = lambda s: re.sub(r"\s+", " ", (s or "").strip().lower())
    if any(norm(h[j]) and norm(h[j]) == norm(h[j - 1]) for j in range(2, n)):
        out.append("dup_header")
    if sum(1 for c in h[1:] if not c.strip()) >= max(1, (n - 1) // 3) and n > 2:
        out.append("empty_header_cells")
    if any(len(c.strip()) <= 2 and c.strip() and not c.strip().isdigit() for c in h[1:]) and n > 3:
        out.append("garbled_header")
    if FIG.match(h[1].strip() if n > 1 else "") and sum(bool(FIG.match(c.strip())) for c in h[1:] if c.strip()) >= max(2, (n - 1) // 2) and not re.fullmatch(r"(?:19|20)\d{2}", h[1].strip()):
        out.append("header_is_data")
    for j in range(1, n):
        col = [r[j] for r in body]
        if len(body) >= 4 and sum(1 for c in col if not c.strip()) / len(body) > 0.85:
            out.append("sparse_column")
            break
    if sum(1 for r in body if r[0].strip() == "" and any(c.strip() for c in r[1:])) > 0.25 * len(body):
        out.append("label_missing")
    if len(body) >= 6 and sum(1 for r in body if r[0].strip() and not any(c.strip() for c in r[1:])) > 0.5 * len(body):
        out.append("label_only_rows")
    if any(re.search(r"\d[\d,.]*\s+[(+\-]?\d[\d,.]*%?$", c.strip()) and 4 < len(c) < 26 and not re.search(r"[A-Za-z]", c) for r in body for c in r[1:]):
        out.append("two_numbers_in_cell")
    if any(re.fullmatch(r"[A-Za-z]{1,2}", r[0].strip()) for r in body):
        out.append("fragment_labels")
    prev = None
    for r in body:
        if prev is not None and r == prev and any(c.strip() for c in r):
            out.append("duplicate_rows")
            break
        prev = r
    if any(r[0].strip().endswith(("and", "of", "&", ",", "the")) and any(c.strip() for c in r[1:]) for r in body):
        out.append("wrapped_label_unjoined")
    if b.get("conf") is not None and b["conf"] < 0.7:
        out.append("low_conf")
    if n >= 12:
        out.append("very_wide")
    return out


def scan(doc_filter="", exclude=""):
    from workbench.core import db
    names = {}
    import sqlite3
    c = sqlite3.connect(os.path.join(db.DATA, "app.db"))
    for i, fn, folder in c.execute("select id, filename, folder from documents where status='done'"):
        names[i] = (folder + "/" if folder else "") + fn
    hits = []
    for i, name in names.items():
        if doc_filter and doc_filter.lower() not in name.lower() or exclude and exclude.lower() in name.lower():
            continue
        p = os.path.join(db.RESULTS, i + ".json")
        if not os.path.exists(p):
            continue
        r = json.load(open(p, encoding="utf-8"))
        for pg in r["pages"]:
            for k, b in enumerate(x for x in pg["blocks"] if x["type"] == "table"):
                d = defects(b)
                if d:
                    hits.append({"doc": i, "name": name, "page": pg["page"], "k": k, "tags": d, "dims": f"{len(b['rows'])}x{len(b['rows'][0])}"})
    return hits


SEV = {"label_missing": 5, "header_is_data": 5, "duplicate_rows": 4, "garbled_header": 4, "dup_header": 3, "empty_header_cells": 3, "wrapped_label_unjoined": 3, "two_numbers_in_cell": 3, "label_only_rows": 2, "sparse_column": 2, "low_conf": 2}


def pick(hits, limit):
    """The `limit` worst distinct pages (same PDF stored twice is counted once)."""
    best = {}
    for h in hits:
        key = (os.path.basename(h["name"]), h["page"])
        sc = sum(SEV.get(t, 1) for t in h["tags"])
        if key not in best or sc > best[key][0]:
            best[key] = (sc, h)
    return [h for _, h in sorted(best.values(), key=lambda x: -x[0])[:limit]]


def reparse(hits):
    import pymupdf
    from workbench.core import db
    from workbench.parsing.pdf_parser import parse_page
    by_doc = collections.defaultdict(list)
    for h in hits:
        by_doc[h["doc"]].append(h)
    out = []
    for i, hs in by_doc.items():
        doc = pymupdf.open(os.path.join(db.FILES, i + ".pdf"))
        for pn in sorted({h["page"] for h in hs}):
            try:
                p = parse_page(doc[pn - 1])
            except Exception as e:
                out.append({"doc": i, "name": hs[0]["name"], "page": pn, "k": 0, "tags": ["ERROR " + str(e)[:60]], "dims": ""})
                continue
            for k, b in enumerate(x for x in p["blocks"] if x["type"] == "table"):
                d = defects(b)
                if d:
                    out.append({"doc": i, "name": hs[0]["name"], "page": pn, "k": k, "tags": d, "dims": f"{len(b['rows'])}x{len(b['rows'][0])}"})
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--reparse", action="store_true")
    ap.add_argument("--top", type=int, default=40)
    ap.add_argument("--limit", type=int, default=40, help="pages to re-parse (worst first)")
    ap.add_argument("--doc", default="")
    ap.add_argument("--exclude", default="", help="skip documents whose name contains this")
    a = ap.parse_args()
    hits = scan(a.doc, a.exclude)
    print(f"stored results: {len(hits)} flagged tables")
    cur = reparse(pick(hits, a.limit)) if a.reparse else hits
    if a.reparse:
        print(f"after re-parse with current engine: {len(cur)} flagged")
    cnt = collections.Counter(t for h in cur for t in h["tags"])
    print(dict(cnt.most_common()))
    sev = SEV
    for h in sorted(cur, key=lambda h: -sum(sev.get(t, 1) for t in h["tags"]))[:a.top]:
        print(f"{h['name'][:34]:34} p{h['page']:<4} {h['dims']:>6}  {','.join(h['tags'])}")
