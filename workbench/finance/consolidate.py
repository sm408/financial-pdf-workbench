"""Cross-year consolidation: merge the same table from several filings into one master table.

Each filing shows the current year plus 1-2 prior years. Master = union of all periods ever seen; for a period that appears in several
filings the NEWEST filing's figure is the current value and any different older figure is kept as `prior` (a restatement).
Rows are aligned by standard concept, else normalised label (+ parent), else fuzzy label match.
"""
import difflib
from collections import Counter

from workbench.finance import concepts


def _close(a, b, rel=0.005, ab=1.0):
    return abs(a - b) <= max(ab, rel * max(abs(a), abs(b)))


def _ident(r):
    if r.get("concept") and r["kind"] != "section":
        return ("c", r["concept"])
    parent = concepts.norm(r["path"][-2]) if len(r["path"]) > 1 else ""
    return ("l", concepts.norm(r["label"]), parent)


def _new_row(r, legacy):
    return {"label": r["label"], "level": r["level"], "kind": r["kind"], "concept": r.get("concept"), "path": r["path"], "values": {}, "legacy": legacy,
            "_norm": concepts.norm(r["label"])}


def merge_tables(items):
    """items: [(filing, table)] NEWEST FIRST. filing = {doc_id, fiscal_year, period_end, file}. Returns the master table dict."""
    base = items[0][1]
    mm = base.get("multiplier") or 1
    rows, index, periods = [], {}, {}
    for fi, (f, t) in enumerate(items):
        scale = (t.get("multiplier") or 1) / mm            # bring older filings to the newest filing's units
        occ, used, prev = Counter(), set(), None
        for r in t["rows"]:
            key = _ident(r)
            occ[key] += 1
            k = key + (occ[key],)
            m = index.get(k)
            if m is None and r["kind"] != "section" and fi > 0:   # fuzzy: same kind, very similar label, not already used by this filing
                nl = concepts.norm(r["label"])
                best, score = None, 0.0
                for c in rows:
                    if id(c) in used or c["kind"] != r["kind"] or c["kind"] == "section":
                        continue
                    sc = difflib.SequenceMatcher(None, nl, c["_norm"]).ratio()
                    if sc > score:
                        best, score = c, sc
                if best is not None and score >= 0.86:
                    m = best
            if m is None:
                m = _new_row(r, legacy=fi > 0)
                at = (rows.index(prev) + 1) if prev is not None and prev in rows else 0
                rows.insert(at, m)
            index.setdefault(k, m)
            used.add(id(m))
            prev = m
            for c in t["columns"]:
                if c["key"].startswith("col:"):
                    continue                          # figures under a non-period heading have no place on a timeline
                if c["measure"] != "value":
                    continue
                periods.setdefault(c["key"], {"key": c["key"], "end": c["period"], "type": c["period_type"], "filings": []})
                if f["doc_id"] not in [x["doc_id"] for x in periods[c["key"]]["filings"]]:
                    periods[c["key"]]["filings"].append({"doc_id": f["doc_id"], "fiscal_year": f["fiscal_year"]})
                v = r["values"].get(c["key"])
                if v is None:
                    continue
                v *= scale
                cell = m["values"].get(c["key"])
                if cell is None:
                    m["values"][c["key"]] = {"v": round(v, 6), "src": f["doc_id"], "fy": f["fiscal_year"]}
                elif not _close(cell["v"], v):
                    cell.setdefault("prior", []).append({"v": round(v, 6), "src": f["doc_id"], "fy": f["fiscal_year"]})
                    cell["restated"] = True
    for m in rows:
        m.pop("_norm", None)
    plist = sorted(periods.values(), key=lambda p: (p["end"] or "", p["key"]), reverse=True)
    restated = sum(1 for m in rows for c in m["values"].values() if c.get("restated"))
    return {"table_key": base["table_key"], "statement": base["statement"], "title": base["title"], "units": base["units"], "multiplier": mm, "currency": base["currency"],
            "periods": plist, "rows": rows, "sources": [{"doc_id": f["doc_id"], "fiscal_year": f["fiscal_year"], "period_end": f["period_end"], "file": f["file"]} for f, _ in items],
            "stats": {"filings": len(items), "periods": len(plist), "rows": len(rows), "restated_cells": restated, "legacy_rows": sum(1 for m in rows if m["legacy"])}}


def master_facts(master, entity):
    """Flatten a master table into tidy facts."""
    out = []
    for r in master["rows"]:
        for pk, c in r["values"].items():
            p = next((x for x in master["periods"] if x["key"] == pk), {})
            out.append({"entity": entity, "table_key": master["table_key"], "concept": r["concept"], "label": r["label"], "path": r["path"], "level": r["level"],
                        "period": pk, "period_end": p.get("end"), "period_type": p.get("type"), "value": c["v"], "currency": master["currency"], "units": master["units"],
                        "source_fy": c["fy"], "restated": bool(c.get("restated")), "prior_values": [x["v"] for x in c.get("prior", [])]})
    return out
