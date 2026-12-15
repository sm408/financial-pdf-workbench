"""Candidate search and scoring: which subset of note rows sums to a statement line."""

import itertools
import re

from .constants import ACCEPT, AMBIGUOUS, STATEMENT_TITLE
from .references import NOTE_KEY, strip_refs
from .labels import NEGATABLE, TOTAL_RX, similarity, tokens
from .tables import attr_number, sig_digits


# ----------------------------------------------------------------------------------------------- matching
def is_total_row(tab, i):
    """True if a table row is a total or subtotal."""
    r = tab.rows[i]
    if r.get("kind") == "total" or r.get("subtotal") or TOTAL_RX.search(r.get("label") or ""):
        return True
    return i == tab.numeric_rows[-1] and len(tab.numeric_rows) > 1


def period_keys(t):
    """Statement value columns, newest first: [(key, end)]."""
    cols = [(c["key"], c.get("period") or "") for c in t["columns"] if c.get("measure") == "value" and c.get("period_type") not in ("change",)]
    return sorted(cols, key=lambda x: x[1], reverse=True)


def pool_for(row, st, basis):
    """Figures of the statement line to reconcile: period values (own basis) or numeric attr strings (the parent-company figure of a combined statement)."""
    pk = period_keys(st)
    if basis == "parent":
        eu = st.get("locale") == "eu"
        vals = [attr_number(v, eu) for k, v in (row.get("attrs") or {}).items() if not NOTE_KEY.match(k) and re.search(r"company|parent|perusahaan|induk|母公司", k, re.I)]
        vals = [v for v in vals if v is not None]
        return [(pk[0][0] if pk else "value", vals[0])] if vals and pk else []
    return [(k, row["values"][k]) for k, _ in pk if row["values"].get(k) not in (None, 0)]


def candidate(row, st, pool, refs, tab, basis):
    """Score one note table for one statement line; None when no total of the table reconciles."""
    pm = float(st.get("multiplier") or 1)
    scales = [tab.mult] + ([pm] if tab.mult == 1 and pm != 1 else [])
    best = None
    for tm in scales:
        hits = {}                                             # row -> {pool key: (col, note value)}
        for pkey, v in pool:
            for i, col in tab.find(abs(v) * pm, pm, tm):
                hits.setdefault(i, {}).setdefault(pkey, []).append(col)
        for i, per in hits.items():
            tot = is_total_row(tab, i)
            cols_used, ok = {}, {}
            for pkey, cols in sorted(per.items(), key=lambda kv: kv[0], reverse=True):
                for col in cols:
                    if col not in cols_used.values():
                        cols_used[pkey] = col
                        ok[pkey] = tab.cells[i][col]
                        break
            if not ok:
                continue
            frac = len(ok) / len(pool)
            key = (pool[0][0] in ok, frac, tot, len(ok), i, tm == tab.mult)        # newest period first: a prior-year section of the same table must not win
            if best is None or key > best["key"]:
                best = {"key": key, "row": i, "colmap": cols_used, "notevals": ok, "tm": tm, "frac": frac, "total": tot}
    if not best:
        return None
    note = tab.t.get("note") or {}
    ref = 0.0
    for r in refs:
        if note.get("ref") == r["num"]:
            s = 1.0 if (r["section"] is None or note.get("section") in (None, r["section"])) else 0.55
            if r["section"] is not None and note.get("section") not in (None, r["section"]):
                s = 0.0
            ref = max(ref, s * (0.85 if note.get("inherited") else 1.0))
    ptok = tokens(" ".join([strip_refs(row.get("label") or ""), strip_refs(row.get("label_alt") or ""), row.get("concept") or ""]))
    rowlab = tab.rows[best["row"]].get("label") or ""
    lab = max(similarity(ptok, tab.tok), similarity(ptok, tokens(rowlab)) if not TOTAL_RX.fullmatch(rowlab.strip()) else 0.0)
    single = len(tab.numeric_rows) == 1
    tot = 1.0 if best["total"] else (0.4 if single else 0.0)
    v0 = max(abs(v) for _, v in pool)
    weak = v0 < 1000                                       # small printed figures coincide with unrelated tables (63, 670): they need a reference or a label
    newest = pool[0][0] in best["notevals"]                   # the newest period must reconcile; an older column may legitimately differ (restated, reclassified)
    value = (0.7 if newest else 0.2) + 0.3 * best["frac"]
    score = 0.45 * value + 0.25 * ref + 0.15 * min(1.0, lab * 1.5) + 0.15 * tot + (0.03 if re.search(r"\btotal\b|\bjumlah\b", tab.rows[best["row"]].get("label") or "", re.I) else 0.0)
    if tab.t.get("statement_hint") not in (None, "table"):
        score -= 0.4 if STATEMENT_TITLE.search(tab.t.get("title") or "") else 0.1       # a printed statement is not a note; a note table that merely looks like one is
    if (tab.t.get("pages") or [tab.t.get("page") or 0])[0] < (st.get("pages") or [st.get("page") or 0])[-1]:
        score -= 0.3                                          # notes follow the statements; a table printed before them is management discussion
    if len(pool) > 1 and best["frac"] < 1:
        score -= 0.05
    sig = sig_digits(v0)
    evidence = ref >= 0.8 or lab >= 0.5                       # a matching figure alone is not enough: the note must be cited or named (large figures repeat across tables too)
    if weak and ref < 0.8 and lab < 0.5:
        evidence = False
    if tot == 0 and ref < 0.8:
        evidence = False
    if row.get("_anc") and ref < 0.8 and similarity(tokens(row["_anc"]), tab.tok) < 0.34:
        evidence = False                                      # a generic sub-line ('- related parties') only counts when its parent line fits the note too
    if st["statement"] in ("equity_statement", "comprehensive_income") and ref < 0.8 and lab < 0.5:
        evidence = False                                      # roll-forwards and OCI lines repeat figures of other tables without being broken down by them
    if (tab.t.get("basis") == "parent" or note.get("basis") == "parent") != (basis == "parent" or st.get("basis") == "parent"):
        score -= 0.35                                         # a parent-company note does not support a consolidated line (and vice versa)
    if not evidence:
        score = min(score, AMBIGUOUS - 0.01)
    best.update(score=round(max(0.0, min(0.99, score)), 3), ref=ref, lab=lab, tab=tab)
    return best


def _num(x):
    return round(x, 6) if isinstance(x, float) else x


def _tol(target, n):
    """Rounding allowance when adding printed figures: none for decimals, half a unit per component for whole numbers (>= 100)."""
    if abs(target) >= 100 and float(target).is_integer():
        return 0.5 * max(n, 1)
    return max(1e-6 * abs(target), 0.0051)


def components(tab, m, c0, others_skip):
    """Components of total row m read in column c0: ([(row index | column key, role, flipped)], shape, adds_up).
    A vertical list above the total (leaf rows, or leaf + subtotal structure, with 'Less:' rows negated when needed), else a matrix row."""
    rows, cells = tab.rows, tab.cells
    target = cells[m][c0]
    cand, i = [], m - 1
    while i >= 0 and len(cand) < 80:
        r = rows[i]
        if cells[i].get(c0) is None:
            if r.get("kind") == "section" and cand:
                break                                         # the heading of this block
            i -= 1
            continue
        cand.append(i)
        i -= 1
    cand.reverse()
    sub = lambda j: rows[j].get("kind") == "total" or bool(rows[j].get("subtotal")) or TOTAL_RX.search(rows[j].get("label") or "") is not None
    for k in range(len(cand), 1, -1):                         # the largest block of rows above the total that adds up to it: individual lines, subtotals shown but not added
        suffix = cand[-k:]
        low = min(rows[x].get("level", 1) for x in suffix)
        variants = [("leaf", [j for j in suffix if not sub(j)]), ("top", [j for j in suffix if rows[j].get("level", 1) == low]), ("all", suffix)]
        for _name, use in variants:
            if len(use) < 2:
                continue
            neg = [j for j in use if NEGATABLE.search(rows[j].get("label") or "") and cells[j][c0] > 0]
            for flips in [()] + [c for n in range(1, min(len(neg), 4) + 1) for c in itertools.combinations(neg, n)]:
                total = sum(-cells[j][c0] if j in flips else cells[j][c0] for j in use)
                if abs(total - target) <= _tol(target, len(use)):
                    return [(j, "component" if j in use else ("subtotal" if sub(j) else "memo"), j in flips) for j in suffix], "list", True
    others = {k: v for k, v in cells[m].items() if k not in others_skip and not re.search(r"total|jumlah|合计|grand", k, re.I)}
    if len(others) >= 2 and abs(sum(others.values()) - target) <= _tol(target, len(others)):
        return [(k, "component", False) for k in others], "matrix", True
    leaf = [j for j in cand if not sub(j)][-12:]
    if leaf:
        return [(j, "component", False) for j in leaf], "list", False        # nothing adds up: show the nearest block, flagged as not reconciling
    return [], ("single" if len(tab.numeric_rows) == 1 else "list"), False


def build_link(row, st, tab, c, basis, pool, alternatives, why):
    """Build the link record from a note row to a statement line, with the scaling applied."""
    t, pm, tm = tab.t, float(st.get("multiplier") or 1), c["tm"]
    m, colmap = c["row"], c["colmap"]
    conv = tm / pm                                            # note figure -> statement scale
    pv = dict(pool)
    sgn = {k: (1 if (pv[k] >= 0) == (c["notevals"][k] >= 0) else -1) for k in colmap}          # a deduction printed positive in the note, negative in the statement
    c0 = next(iter(colmap.values()))
    comps, shape, adds = components(tab, m, c0, set(colmap.values()))
    near = lambda a, b: abs(a - b) * pm <= 0.5 * max(pm, tm) + 0.0051 if pm != tm else abs(a - b) <= max(1e-6 * abs(b), 0.0051)
    periods = {}
    for k, col in colmap.items():
        note = c["notevals"][k] * conv * sgn[k]
        periods[k] = {"statement": _num(pv[k]), "note": _num(note), "column": col, "diff": _num(note - pv[k]), "ok": bool(near(note, pv[k]))}
    p0 = next(iter(colmap))
    out, by_period = [], {k: {"sum": 0.0, "reported": periods[k]["note"]} for k in colmap}
    for j, role, flipped in comps:
        if shape == "matrix":
            r = tab.rows[m]
            vals = {p0: _num(tab.cells[m][j] * conv * sgn[p0])}
            out.append({"row_id": r.get("row_id"), "row_key": r.get("row_key"), "label": j.split(":", 1)[-1].replace("-", " ").strip().capitalize(), "level": 1, "kind": "line",
                        "role": role, "values": vals, "trace": {"table_id": t["table_id"], "row_id": r.get("row_id"), "page": r.get("page") or t.get("page"), "column": j}})
            by_period[p0]["sum"] += vals[p0]
            continue
        r = tab.rows[j]
        vals = {}
        for k, col in colmap.items():
            v = tab.cells[j].get(col)
            if v is not None:
                vals[k] = _num(v * conv * sgn[k] * (-1 if flipped else 1))
                if role == "component":
                    by_period[k]["sum"] += vals[k]
        out.append({"row_id": r.get("row_id"), "row_key": r.get("row_key"), "label": r.get("label") or "", "level": r.get("level", 1), "kind": r.get("kind", "line"), "role": role,
                    "values": vals, "trace": {"table_id": t["table_id"], "row_id": r.get("row_id"), "page": r.get("page") or t.get("page")}})
    reconciles = adds
    for k, v in by_period.items():
        v["sum"] = _num(v["sum"])
        v["difference"] = _num(v["reported"] - v["sum"]) if comps else None
        if comps and not near(v["reported"], v["sum"]) and not (adds and abs(v["difference"]) <= _tol(v["reported"] / conv, len(comps)) * conv):
            reconciles = False
    note = t.get("note")
    method = ["value"] + (["note_ref"] if c["ref"] >= 0.8 else []) + (["label"] if c["lab"] >= 0.5 else []) + (["total_row"] if c["total"] else []) + list(why)
    tot = tab.rows[m]
    manual = "manual" in why
    folded = manual or (adds and shape != "single")           # a breakdown must really decompose the figure; otherwise the note is only a reference
    return {"id": f"{row.get('row_key')}->{t.get('table_key')}" + ("@parent" if basis == "parent" else ""),
            "status": ("matched" if c["score"] >= ACCEPT else "ambiguous") if folded else "reference",
            "confidence": 1.0 if manual else c["score"], "basis": basis, "method": method, "shape": shape,
            "source": {"table_id": t["table_id"], "table_key": t.get("table_key"), "page": t.get("page"), "pages": t.get("pages") or [t.get("page")],
                       "note": ({k: note.get(k) for k in ("ref", "section", "title", "heading", "page")} if note else None),
                       "total_row_id": tot.get("row_id"), "total_row_label": tot.get("label")},
            "periods": periods, "components": out, "reconciliation": {"reconciles": bool(reconciles), "by_period": by_period},
            "scale": {"statement": pm, "note": tm, "assumed": tm != tab.mult}, "sign_flipped": [k for k, v in sgn.items() if v < 0], "alternatives": alternatives}
