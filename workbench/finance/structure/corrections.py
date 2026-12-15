"""Apply user corrections (edits, splits, level changes) on top of auto-structured tables."""

from collections import Counter
from workbench.finance import concepts

from .columns import parse_column, parse_date, slug
from .tables import _periods


def _continues(a, b):
    if b["statement"] not in ("table", a["statement"]) or (b["title"] and not b["continued"] and b["title"] != a["title"]):
        return False                                            # a differently titled statement starts here
    ka, kb = [c["key"] for c in a["columns"]], [c["key"] for c in b["columns"]]
    if not ka or not kb or (set(ka) != set(kb) and len(ka) != len(kb)):
        return None
    if b["continued"]:
        return "marker"                                         # the page says "(continued)" / "(lanjutan)"
    if a["statement"] == "balance_sheet":                       # untitled follow-on page: only while the balance sheet is still open
        got = {r["concept"] for r in a["rows"]}
        return "columns" if "TotalLiabilitiesAndEquity" not in got else None     # a guess: same number of columns, statement still open
    if a["statement"] == "cash_flow":                           # likewise until the closing cash balance has been printed
        got = {r["concept"] for r in a["rows"]}
        return "columns" if "NetCashOperating" in got and "CashEnding" not in got else None
    return None


def _append(a, b, reason="manual"):
    ka, kb = [c["key"] for c in a["columns"]], [c["key"] for c in b["columns"]]
    free = [k for k in ka if k not in kb]
    remap = {}
    for k in kb:                                               # columns that do not match by key are paired in order
        if k not in ka and free:
            remap[k] = free.pop(0)
    a.setdefault("merges", []).append({"page": b["page"], "reason": reason, "table": b.get("table_id")})
    a["crops"] = (a.get("crops") or []) + (b.get("crops") or [])
    while a["rows"] and b["rows"] and b["rows"][0]["label"] and b["rows"][0]["label"] == a["rows"][-1]["label"] \
            and {remap.get(k, k): v for k, v in b["rows"][0]["values"].items()} == a["rows"][-1]["values"]:
        b["rows"].pop(0)                                         # the page repeats the previous page's last total at its top
    for r in b["rows"]:
        r["values"] = {remap.get(k, k): v for k, v in r["values"].items()}
        if r.get("text"):
            r["text"] = {remap.get(k, k): v for k, v in r["text"].items()}
        r["page"] = b["page"]
    for r in a["rows"]:
        r.setdefault("page", a["page"])
    a["rows"] += b["rows"]
    a["pages"].append(b["page"])
    seen = Counter()
    for i, r in enumerate(a["rows"], 1):
        r["row_id"] = f"r{i}"
        k = slug(r["label"], 60)
        seen[k] += 1
        r["row_key"] = f"{k}#{seen[k]}"
    assign_paths(a["rows"])
    for r in b["rows"]:                                         # concepts depend on the statement the row ends up in
        if r["kind"] != "section":
            alt = r.get("label_alt")
            r["concept"] = concepts.match(f"{r['label']} / {alt}" if alt else r["label"], a["statement"], r["path"][:-1])
    a["attributes"] = sorted(set(a["attributes"]) | set(b["attributes"]))


# ---------------------------------------------------------------------------------------------------- corrections (edit in place)
def assign_paths(rows):
    """Recompute `path` for every row from its level / kind / label (after the user changed levels, kinds, labels or rows)."""
    stack = []
    for r in rows:
        level = max(1, min(4, r["level"]))
        while stack and stack[-1][0] >= level:
            stack.pop()
        r["path"] = ([s[1] for s in stack] + [r["label"]])[-4:]
        if r["kind"] == "section":
            stack.append((level, r["label"]))


def _row(t, key):
    return next((r for r in t["rows"] if r.get("row_key") == key or r["row_id"] == key), None)


def _renumber(rows):
    seen = Counter()
    for i, r in enumerate(rows, 1):
        r["row_id"] = f"r{i}"
        k = slug(r["label"], 60)
        seen[k] += 1
        r["row_key"] = f"{k}#{seen[k]}"
    assign_paths(rows)


def _split_at(doc, t, idx, page=None):
    """Cut table `t` before row index `idx`; the lower part becomes a new ordinary table right after it."""
    import copy
    new = copy.deepcopy(t)
    new["rows"], t["rows"] = t["rows"][idx:], t["rows"][:idx]
    pg = page or new["rows"][0].get("page") or t["page"]
    pages = t.get("pages") or [t["page"]]
    t["pages"] = [p for p in pages if p < pg] or [pages[0]]
    new["pages"] = [p for p in pages if p >= pg] or [pg]
    new["page"] = new["pages"][0]
    t["merges"] = [m for m in t.get("merges", []) if m["page"] < pg]
    new["merges"] = []
    new.update(statement="table", edited=True, continued=False, basis=None)
    first = next((r["label"] for r in new["rows"] if r["label"]), "part")
    base = f"{t['table_key'].split('.')[0]}.TBL.{slug(first)}"
    taken = {x["table_id"] for x in doc["tables"]}
    tid, n = base, 2
    while tid in taken:
        tid, n = f"{base}-{n}", n + 1
    new.update(table_id=tid, table_key=tid, checks=[])
    for r in new["rows"]:
        r.pop("page", None)
    for r in t["rows"]:
        if t["pages"] == [t["page"]]:
            r.pop("page", None)
    _renumber(t["rows"])
    _renumber(new["rows"])
    doc["tables"].insert(doc["tables"].index(t) + 1, new)
    return new


def apply_corrections(doc, ops):
    """Replay user corrections, in order, on top of the parsed tables. Each op names its table by the table_id current at that point."""
    fye = parse_date((doc["document"] or {}).get("period_end") or "")
    for cid, op in ops:
        t = next((x for x in doc["tables"] if op.get("table") in (x["table_id"], x["table_key"])), None)
        kind = op.get("op")
        if not t:
            continue
        if kind == "delete_table":
            doc["tables"].remove(t)
            continue
        if kind in ("set_supporting", "clear_supporting", "mark_table"):        # applied by breakdown.link / demote_strays
            continue
        t["edited"] = True
        if kind == "merge_tables":                                # join other tables (any pages) below this one
            for o in sorted([x for x in doc["tables"] if x["table_id"] in (op.get("tables") or []) and x is not t], key=lambda x: x["page"]):
                t.setdefault("pages", [t["page"]])
                _append(t, o, "manual")
                doc["tables"].remove(o)
            continue
        if kind == "unmerge_table":                               # undo an automatic (or manual) page join
            idx = next((i for i, r in enumerate(t["rows"]) if r.get("page") == op.get("page")), None)
            if idx:
                _split_at(doc, t, idx, op.get("page"))
            continue
        if kind == "split_table":
            r0 = _row(t, op.get("row"))
            if r0 and t["rows"].index(r0) > 0:
                _split_at(doc, t, t["rows"].index(r0))
            continue
        if kind == "delete_column":
            col = op.get("col")
            t["columns"] = [c for c in t["columns"] if c["key"] != col]
            t["periods"] = _periods(t["columns"])
            for r in t["rows"]:
                r["values"].pop(col, None)
                r.get("text", {}).pop(col, None)
            if col in t.get("attributes", []):
                t["attributes"].remove(col)
                for r in t["rows"]:
                    r.get("attrs", {}).pop(col.split(":", 1)[-1], None)
            continue
        if kind == "merge_columns":                               # a column split in two by the layout: first value wins, the second column disappears
            a, b = (op.get("cols") or [None, None])[:2]
            for r in t["rows"]:
                if b in r["values"] and a not in r["values"]:
                    r["values"][a] = r["values"][b]
                r["values"].pop(b, None)
            t["columns"] = [c for c in t["columns"] if c["key"] != b]
            t["periods"] = _periods(t["columns"])
            continue
        if kind == "merge_rows":                                  # one label that was split over two rows
            rows = [_row(t, k) for k in (op.get("rows") or [])[:2]]
            if len(rows) == 2 and all(rows):
                r1, r2 = rows
                r1["label"] = f"{r1['label']} {r2['label']}".strip()
                if r2.get("label_alt"):
                    r1["label_alt"] = f"{r1.get('label_alt', '')} {r2['label_alt']}".strip()
                for k, v in r2["values"].items():
                    r1["values"].setdefault(k, v)
                if r2["values"] and not r1["values"]:
                    r1["kind"] = r2["kind"]
                if r2.get("attrs"):
                    r1.setdefault("attrs", {}).update({k: v for k, v in r2["attrs"].items() if k not in r1.get("attrs", {})})
                t["rows"].remove(r2)
                r1["edited"] = True
                assign_paths(t["rows"])
            continue
        if kind == "set_table":
            for f in ("title", "units", "currency", "multiplier", "statement"):
                if f in op and op[f] not in (None, ""):
                    t[f] = op[f]
            if op.get("statement"):
                t["statement_hint"] = op["statement"]
            if op.get("table_id"):
                t["table_id"] = t["table_key"] = op["table_id"]
            continue
        if kind == "set_column":
            col = next((c for c in t["columns"] if c["key"] == op.get("col")), None)
            if col:
                new = parse_column(op["header"], [op["header"]], t["statement"], fye)
                if new["measure"] == "attr":      # not a period: keep it as a plain label
                    col["header"], col["label"] = [op["header"]], op["header"]
                else:
                    old = col["key"]
                    key = new["key"] if new["key"] == old or all(c["key"] != new["key"] for c in t["columns"]) else new["key"] + "#2"
                    col.update(new, key=key, edited=True)
                    for r in t["rows"]:
                        if old in r["values"]:
                            r["values"][key] = r["values"].pop(old)
                        if old in r.get("text", {}):
                            r["text"][key] = r["text"].pop(old)
                    t["periods"] = _periods(t["columns"])
            continue
        if kind == "add_row":
            after = _row(t, op.get("after")) if op.get("after") else None
            level = op.get("level") or (after["level"] if after else 1)
            new = {"row_id": f"n{cid}", "row_key": op.get("row_key") or f"new-{cid}", "level": level, "path": [], "label": op.get("label", ""),
                   "kind": op.get("kind", "line"), "concept": op.get("concept"), "values": {k: v for k, v in (op.get("values") or {}).items() if v is not None},
                   "edited": True, "added": True}
            t["rows"].insert((t["rows"].index(after) + 1) if after else 0, new)
            assign_paths(t["rows"])
            continue
        r = _row(t, op.get("row"))
        if not r:
            continue
        if kind == "delete_row":
            t["rows"].remove(r)
            assign_paths(t["rows"])
        elif kind == "set_value":
            col = op.get("col")
            if op.get("value") is None:
                r["values"].pop(col, None)
            else:
                r["values"][col] = float(op["value"])
            r["edited"] = True
            r.setdefault("edits", [])
            if col not in r["edits"]:
                r["edits"].append(col)
        elif kind in ("set_label", "set_row"):
            for f in ("label", "level", "kind", "concept"):
                if f in op:
                    r[f] = op[f] if f != "level" else max(1, min(4, int(op[f])))
            r["edited"] = True
            assign_paths(t["rows"])
    return doc
