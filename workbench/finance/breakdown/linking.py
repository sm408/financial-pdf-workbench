"""Link note breakdown tables to the statement line they explain (components sum to the line item)."""

from .constants import ACCEPT, AMBIGUOUS, MAIN
from .references import refs_of, strip_refs
from .labels import similarity, tokens
from .tables import Tab
from .matching import build_link, candidate, pool_for


# ----------------------------------------------------------------------------------------------- the pass
def _overrides(ops):
    pins, cleared = {}, set()
    for _cid, op in ops or []:
        if op.get("op") == "set_supporting":
            pins[(op.get("table"), op.get("row_key"))] = op.get("source")
            cleared.discard((op.get("table"), op.get("row_key")))
        elif op.get("op") == "clear_supporting":
            cleared.add((op.get("table"), op.get("row_key")))
            pins.pop((op.get("table"), op.get("row_key")), None)
    return pins, cleared


def link(doc, ops=None):
    """Attach `supporting` to eligible rows of every main statement, in place.  Never raises: a failure leaves the document as it was."""
    try:
        _link(doc, ops)
    except Exception as e:                                    # a breakdown is an enrichment; it must never break the statement
        for t in doc.get("tables", []):
            for r in t.get("rows", []):
                r.pop("supporting", None)
        doc.setdefault("warnings", []).append(f"supporting breakdowns skipped: {e}")
    return doc


GENERIC = {"pihak", "berelasi", "ketiga", "related", "party", "parties", "third", "bagian", "jangka", "panjang", "pendek", "long", "term", "short", "portion",
           "noncurrent", "entitas", "afiliasi", "affiliate", "affiliates", "subsidiaries", "associates"}


def _context(row, anc):
    """Name of what a generic sub-line ('- Pihak berelasi', '- bagian lancar') is a part of: the nearest section above it that says something."""
    if row.get("kind") == "section":
        return None
    own = tokens(row.get("label") or "")
    if own and not own <= GENERIC:
        return None
    for lab in reversed((row.get("path") or [])[:-1]):
        t = tokens(lab)
        if t and not t <= GENERIC:
            return strip_refs(lab)
    return strip_refs(anc.get("label") or "") if anc is not None else None


def _link(doc, ops):
    tables = doc["tables"]
    notes = [Tab(t) for t in tables if t["statement"] == "table" and t.get("mark") != "ignore"]       # an ignored table is never a source
    if not notes:
        return
    pins, cleared = _overrides(ops)
    by_key = {n.t["table_key"]: n for n in notes}
    n_links = 0
    for st in tables:
        if st["statement"] not in MAIN:
            continue
        parent_stmt = st.get("basis") == "parent"
        stack = []                                            # ancestors by indentation: a sub-line ('- Pihak berelasi') inherits its parent line's note and name
        for row0 in st["rows"]:
            while stack and stack[-1][0] >= row0.get("level", 1):
                stack.pop()
            anc = stack[-1][1] if stack and stack[-1][1].get("kind") != "section" and stack[-1][1].get("values") else None
            stack.append((row0.get("level", 1), row0))
            row = row0
            ctx = _context(row0, anc)
            if ctx:
                row = dict(row0, label=f"{ctx} {row0.get('label') or ''}".strip())
                row["_anc"] = ctx
            if row.get("kind") == "section" or not row.get("values") or (not (row.get("label") or "").strip() and not refs_of(row0)):
                continue                                      # a line with neither a name nor a note reference gives nothing to go on
            if (st["table_id"], row.get("row_key")) in cleared or (st["table_key"], row.get("row_key")) in cleared:
                continue
            refs = refs_of(row0) or (refs_of(anc) if anc is not None and row0.get("kind") != "section" else [])
            pin = pins.get((st["table_id"], row.get("row_key"))) or pins.get((st["table_key"], row.get("row_key")))
            bases = [(None, refs)]
            sections = []
            for r in refs:
                if r["section"] and r["section"] not in sections:
                    sections.append(r["section"])
            if len(sections) > 1 and not parent_stmt:
                bases = [(None, [r for r in refs if r["section"] in (None, sections[0])]), ("parent", [r for r in refs if r["section"] == sections[1]])]
            links = []
            for basis, brefs in bases:
                pool = pool_for(row, st, basis)
                if not pool:
                    continue
                if pin and basis is None:
                    tab = by_key.get(pin) or next((n for n in notes if n.t["table_id"] == pin), None)
                    if tab:
                        c = candidate(row, st, pool, brefs, tab, basis)
                        if c:
                            c["score"] = max(c["score"], 0.99)
                            links.append(build_link(row, st, tab, c, basis, pool, [], ["manual"]))
                            continue
                cands = []
                for tab in notes:
                    c = candidate(row, st, pool, brefs, tab, basis)
                    if c and c["score"] >= AMBIGUOUS:
                        cands.append(c)
                if not cands:
                    continue
                cands.sort(key=lambda c: (-c["score"], -c["lab"], c["tab"].t.get("page") or 0))
                built = [(c, build_link(row, st, c["tab"], c, basis, pool, [], [])) for c in cands[:5]]
                rank = {"matched": 0, "ambiguous": 1, "reference": 2}
                built.sort(key=lambda x: (rank[x[1]["status"]], -x[0]["score"], -x[0]["lab"]))     # a table that really decomposes the figure beats a summary that only repeats it
                top, lk = built[0]
                alts = [{"table_id": c["tab"].t["table_id"], "table_key": c["tab"].t["table_key"], "page": c["tab"].t.get("page"), "confidence": c["score"]}
                        for c, other in built[1:] if other["status"] != "reference" or c["ref"] >= 0.8]
                lk["alternatives"] = alts
                if lk["status"] == "reference" and top["ref"] < 0.8:
                    continue                                  # the figure shows up in a table that does not break it down (an EPS or tax reconciliation): leave the line as printed
                second = built[1] if len(built) > 1 and built[1][1]["status"] == lk["status"] else None
                if second and lk["status"] == "matched" and top["score"] - second[0]["score"] < 0.04 and top["ref"] < 0.8 and top["lab"] <= second[0]["lab"] + 0.05:
                    lk["status"] = "ambiguous"                # two equally good tables and nothing (reference, label) to choose: do not guess
                    lk["confidence"] = round(min(lk["confidence"], ACCEPT - 0.01), 3)
                    lk["alternatives"] = [{"table_id": top["tab"].t["table_id"], "table_key": top["tab"].t["table_key"], "page": top["tab"].t.get("page"), "confidence": top["score"]}] + alts
                links.append(lk)
            if links:
                row0["supporting"] = links
                n_links += 1
    _crosslink(tables)
    doc["summary"]["supporting"] = {"lines": n_links, "matched": sum(1 for t in tables if t["statement"] in MAIN for r in t["rows"] for l in r.get("supporting", []) if l["status"] == "matched")}


def _crosslink(tables):
    """The same figure printed on another statement (cash at end of year on the cash flow = cash on the balance sheet) shares the balance-sheet line's breakdown."""
    bs = [(t, r) for t in tables if t["statement"] == "balance_sheet" for r in t["rows"] if any(l["status"] == "matched" and l["basis"] is None for l in r.get("supporting", []))]
    if not bs:
        return
    for st in tables:
        if st["statement"] not in MAIN or st["statement"] == "balance_sheet":
            continue
        for row in st["rows"]:
            if row.get("supporting") or row.get("kind") == "section" or not row.get("values"):
                continue
            ptok = tokens(strip_refs(row.get("label") or ""))
            for bt, br in bs:
                if similarity(ptok, tokens(strip_refs(br.get("label") or ""))) < 0.5:
                    continue
                shared = [k for k, v in row["values"].items() if v and any(abs(abs(v) * float(st.get("multiplier") or 1) - abs(bv) * float(bt.get("multiplier") or 1)) < 0.5 * float(bt.get("multiplier") or 1)
                                                                       for bv in br["values"].values() if bv)]
                if not shared:
                    continue
                src = next(l for l in br["supporting"] if l["status"] == "matched" and l["basis"] is None)
                cp = dict(src)
                cp["id"] = f"{row.get('row_key')}->{src['source']['table_key']}"
                cp["method"] = [m for m in src["method"] if m != "note_ref"] + ["statement_crosslink"]
                cp["confidence"] = round(src["confidence"] * 0.9, 3)
                cp["crosslink"] = {"table_id": bt["table_id"], "row_id": br.get("row_id"), "label": br.get("label")}
                row["supporting"] = [cp]
                break
