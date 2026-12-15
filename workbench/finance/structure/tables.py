"""Turn parsed rows into structured tables: hierarchy levels, subtotals, wrapped labels, equity packing."""

import re
from collections import Counter
from workbench.finance import concepts
from workbench.finance import i18n
from workbench.finance import financial

from .columns import CONT_RX, NOTES_RX, _shared_prefix, clean_pieces, parse_column, slug, table_locale


# ---------------------------------------------------------------------------------------------------- rows
TOTAL_RX = re.compile(r"^\s*(total|subtotal|jumlah|summe|gesamt|totale?\b|总计|合计|net (income|loss|earnings)( \(loss\))?( attributable.*)?\s*$|net (cash|increase|decrease|change)|laba (rugi )?(bruto|usaha|bersih|sebelum)|"
                      r"gross (profit|margin)|(income|loss|profit)( \(loss\))? (from operations|before)|operating (income|profit|loss))", re.I)


def _levels(rows, styles):
    """Hierarchy level 1-4 per body row from label indent + boldness (bold outranks plain at the same indent)."""
    keys = []
    for i, r in enumerate(rows):
        st = styles[i] if styles and i < len(styles) else None
        keys.append((st[0], not st[1]) if st and st[0] is not None and r[0] else None)
    ind = sorted({k[0] for k in keys if k})
    groups = []
    for x in ind:                                    # merge indents within 2.5 pt
        if groups and x - groups[-1][-1] <= 2.5:
            groups[-1].append(x)
        else:
            groups.append([x])
    gid = {x: g for g, xs in enumerate(groups) for x in xs}
    combos = sorted({(gid[k[0]], k[1]) for k in keys if k})
    rank = {c: i + 1 for i, c in enumerate(combos)}
    out = []
    for k in keys:
        out.append(min(4, rank[(gid[k[0]], k[1])]) if k else None)
    return out


def _repair_totals(rows):
    """Layout can't always tell which section a total closes (cash-flow totals share the indent of the lines above). When a total does not
    equal the lines under its apparent parent, try each ancestor and re-parent the total to the one whose lines it does equal."""
    def close(a, b):
        return abs(a - b) <= max(1.0, 0.005 * max(abs(a), abs(b)))
    for i, r in enumerate(rows):
        if r["kind"] != "total" or len(r["path"]) < 2 or not r["values"]:
            continue
        k = next(iter(r["values"]))
        v = r["values"][k]
        def under(prefix):
            return [q["values"][k] for q in rows[:i] if q["kind"] == "line" and q["path"][:len(prefix)] == prefix and k in q["values"]]
        parent = r["path"][:-1]
        if len(under(parent)) >= 2 and close(sum(under(parent)), v):
            continue                                              # already consistent
        for m in range(len(parent) - 1, -1, -1):                  # shallower ancestors (down to the whole table)
            vals = under(parent[:m])
            if len(vals) >= 2 and close(sum(vals), v):
                r["path"] = parent[:m] + [r["label"]]
                r["level"] = min(4, m + 1)
                r["repaired"] = True
                break


def _pack_equity(hdr, paths, body, fold, eu):
    """Wide equity tables: right-aligned figures fall into other grid columns than their (left-aligned, wrapped) headings. Pair the k-th figure of every
    row with the k-th heading group instead."""
    if not fold:
        return None
    n = len(hdr)
    parts = Counter(p for f in fold for p in set(f))
    shared = [p for p, c in parts.items() if c >= 3]                      # a parent phrase spanning several columns
    own = [[p for p in f if p not in shared] for f in fold]
    notes = next((j for j in range(1, n) if own[j] and NOTES_RX.search(" ".join(own[j]))), None)
    alt = n - 1 if sum(1 for r in body if r[-1] and financial.to_number(r[-1], eu) is None) >= 2 and not own[n - 1] else None
    groups = [j for j in range(1, n) if own[j] and j != notes and j != alt]
    if len(groups) < 3:
        return None
    first = groups[0]
    lead = notes is not None or any(r[j] for r in body for j in range(1, first))       # note references sit left of the first figure column
    rows = []
    for r in body:
        nums = [r[j] for j in range(first, n) if j != alt and r[j]]
        if nums and len(nums) != len(groups):
            return None
        rows.append([r[0]] + ([", ".join(c for c in r[1:first] if c)] if lead else []) + (nums or [""] * len(groups)) + ([r[alt]] if alt else []))
    new_hdr = [""] + (["Notes"] if lead else []) + [" ".join(own[j]) for j in groups] + ([""] if alt else [])
    new_paths = [[]] + ([["Notes"]] if lead else []) + [list(own[j]) for j in groups] + ([[]] if alt else [])
    return new_hdr, new_paths, rows


def _subtotals(rows):
    """An unlabeled figure line that equals the lines above it (up to the previous subtotal/section) is a subtotal."""
    for i, r in enumerate(rows):
        if r["label"] or not r["values"] or r["kind"] != "line":
            continue
        k = next(iter(r["values"]))
        acc, j = 0.0, i - 1
        while j >= 0 and rows[j]["kind"] == "line" and k in rows[j]["values"] and rows[j]["label"]:
            acc += rows[j]["values"][k]
            if abs(acc - r["values"][k]) <= max(1.0, 0.005 * abs(r["values"][k])) and i - j >= 2:
                r["kind"], r["label"], r["subtotal"] = "total", "Subtotal", True
                r["path"] = r["path"][:-1] + ["Subtotal"]
                break
            j -= 1


def _merge_wrapped(body, alt, styles):
    """Merge rows that are the wrapped halves of one label ('Saldo per 1 Januari 2025/' + '31 Desember 2024', 'LIABILITAS JANGKA' + 'PENDEK')."""
    out, oa, os_ = [], [], []
    for i, r in enumerate(body):
        a = alt[i] if alt else ""
        st = styles[i] if styles and i < len(styles) else None
        if out:
            p = out[-1]
            pl, nl = (p[0] or "").strip(), (r[0] or "").strip()
            p_vals = any(c for c in p[1:])
            wrap = pl.endswith(("/", ",")) or (not p_vals and nl[:1] in ("(",) + tuple("abcdefghijklmnopqrstuvwxyz") and not pl.endswith((".", ":"))) \
                or (not p_vals and not oa[-1] and a and len(pl.split()) <= 4)
            if wrap and pl and nl:
                p[0] = f"{pl} {nl}"
                for j in range(1, len(r)):
                    if r[j] and not p[j]:
                        p[j] = r[j]
                oa[-1] = f"{oa[-1]} {a}".strip()
                continue
        out.append(list(r))
        oa.append(a)
        os_.append(st)
    return out, (oa if alt else None), os_


def build_table(block, ctx):
    """Structure one parsed table block: columns, rows, levels, subtotals, concepts."""
    rows, meta_t = block["rows"], block.get("meta") or {}
    statement = meta_t.get("statement_type", "table")
    title = meta_t.get("title") or ""
    hdr, body = rows[0], rows[1:]
    styles = (block.get("styles") or [])[1:]
    eu = table_locale(rows, ctx["lang"])
    paths = block.get("header_paths") or []
    cols, used = [], Counter()
    body0 = body
    if statement == "equity_statement":           # wide equity tables print their column headings as label-less rows above the data
        k = 0
        while k < len(body) and not (body[k][0] or "").strip() and not any(financial.to_number(c, eu) is not None for c in body[k][1:]):
            k += 1
        if k:
            fold = []
            for j in range(len(hdr)):
                parts = []
                for b in body[:k]:
                    if j < len(b) and b[j] and b[j] not in parts:
                        parts.append(b[j])
                fold.append(parts)
            hdr = [h or " ".join(fold[j]) for j, h in enumerate(hdr)]
            paths = [(paths[j] if j < len(paths) and paths[j] else fold[j]) for j in range(len(hdr))]
            body, styles = body[k:], styles[k:]
        packed = _pack_equity(hdr, paths, body, fold if k else None, eu)
        if packed:
            hdr, paths, body = packed
        keep = [0] + [j for j in range(1, len(hdr)) if any(j < len(r) and r[j] for r in body)]      # drop cell columns that never hold anything
        if len(keep) < len(hdr):
            hdr = [hdr[j] for j in keep]
            paths = [paths[j] if j < len(paths) else [] for j in keep]
            body = [[r[j] if j < len(r) else "" for j in keep] for r in body]
    for j in range(1, len(hdr)):
        pcs = clean_pieces(paths[j]) if j < len(paths) and paths[j] else None
        h = " ".join(pcs) if pcs else ("" if (j < len(paths) and paths[j]) else hdr[j])
        c = parse_column(h or hdr[j], pcs, statement, ctx["fye"])
        used[c["key"]] += 1
        if used[c["key"]] > 1:
            c["key"] += f"#{used[c['key']]}"
        cols.append(c)
    _shared_prefix(cols)
    for j, c in enumerate(cols):                   # a column of short note references (2g, 44b, 27) is the Notes column whatever its header says
        if c["measure"] == "attr" and c["key"] != "attr:notes":
            cells = [r[j + 1] for r in body if j + 1 < len(r) and r[j + 1]]
            if len(cells) >= 2 and all(len(x) <= 14 and re.fullmatch(r"\d{1,3}[a-z]?(?:\s*[,;]\s*\d{0,3}[a-z]?)*", x.strip(), re.I) for x in cells):
                c.update(key="attr:notes", header=["Notes"], label="Notes")
    alt, alt_hdr = None, ""   # a trailing text column without a period is the second-language label (bilingual statements print both)
    last_h = cols[-1]["label"] if cols else ""
    if len(hdr) > 2 and cols[-1]["measure"] != "change" and not NOTES_RX.search(last_h) \
            and sum(1 for c in cols[:-1] if c.get("period") or c["measure"] == "component") >= 2 \
            and not any(financial.to_number(r[-1], eu) is not None for r in body if r[-1]) and sum(1 for r in body if r[-1]) >= max(2, len(body) // 5):
        alt = [r[-1] for r in body]
        alt_hdr = (hdr[-1] or "").strip()
        cols = cols[:-1]
        body = [r[:-1] for r in body]
        hdr = hdr[:-1]
    if statement == "equity_statement" and body and (hdr[0] or "").strip() and re.match(r"\s*\d", body[0][0] or ""):
        body[0][0] = f"{hdr[0].strip()} {body[0][0].strip()}"          # the opening-balance caption sits in the header cell: 'Saldo per 1 Januari 2024/' + '31 Desember 2023'
        if alt is not None and alt_hdr:
            alt[0] = f"{alt_hdr} {alt[0]}".strip()
    if statement != "table" or alt:
        body, alt, styles = _merge_wrapped(body, alt, styles)
    levels = _levels(body, styles)
    have_styles = any(levels)
    out_rows, stack, sec_level, seen_labels = [], [], 0, Counter()
    for i, r in enumerate(body):
        label = (r[0] or "").strip()
        nums = [financial.to_number(c, eu) for c in r[1:]]
        has_vals = any(v is not None for v in nums)
        has_text = any(c for c in r[1:])
        if not label and not has_vals and not has_text:
            continue
        label_alt = (alt[i] if alt else "").strip()
        concept0 = concepts.match(f"{label} / {label_alt}" if label_alt else label, statement, [s[1] for s in stack])
        opening_line = statement in ("cash_flow", "comprehensive_income", "equity_statement") and re.match(r"\s*net (income|loss|earnings)\b", label, re.I)             and not re.search(r"attributable|realized|reclass|included", label, re.I)       # the first line of those statements, not a total
        is_total = (bool(TOTAL_RX.match(label)) or bool(i18n.TOTAL_LABEL.search(label)) or concept0 in concepts.TOTAL_CONCEPTS) and not opening_line
        kind = "section" if (label and not has_vals) else "total" if is_total else "line"
        level = levels[i] if have_styles and levels[i] else None
        if level is None:                                      # no layout information: infer from the sections seen so far
            level = 1 if (kind == "section" and not stack) else (stack[-1][0] + 1 if stack else 1)
        level = max(1, min(4, level))
        while stack and stack[-1][0] >= level:
            stack.pop()
        path = ([s_[1] for s_ in stack] + [label])[-4:]
        concept = None if kind == "section" else concepts.match(f"{label} / {label_alt}" if label_alt else label, statement, [s_[1] for s_ in stack])
        if kind == "section":
            stack.append((level, label))
        seen_labels[slug(label, 60)] += 1
        row = {"row_id": f"r{len(out_rows) + 1}", "row_key": f"{slug(label, 60)}#{seen_labels[slug(label, 60)]}", "level": level, "path": path,
               "label": label, "kind": kind, "concept": concept, "values": {}}
        attrs = {}
        for c, v, cell in zip(cols, nums, r[1:]):
            if c["measure"] == "attr":
                if cell:
                    k_ = re.sub(r"#\d+$", "", c["key"].split(":", 1)[1])
                    attrs[k_] = f"{attrs[k_]}, {cell}" if k_ in attrs and cell not in attrs[k_] else cell
            elif v is not None:
                row["values"][c["key"]] = v
            elif cell and cell not in ("-", "—"):
                row.setdefault("text", {})[c["key"]] = cell
        if attrs:
            row["attrs"] = attrs
        if label_alt:
            row["label_alt"] = label_alt
        if not label:
            row["unlabeled"] = True
        out_rows.append(row)
    _subtotals(out_rows)
    _repair_totals(out_rows)
    value_cols = [c for c in cols if c["measure"] != "attr"]
    cont = bool(CONT_RX.search(title) or any(CONT_RX.search(p) for hp in paths for p in (hp or [])))
    primary = bool(title)            # only a table whose own title names a statement gets the standard BS/IS/CF/EQ/CI id
    return {"statement": statement if primary else "table", "statement_hint": statement, "title": title, "units": meta_t.get("units"), "multiplier": meta_t.get("multiplier", 1),
            "currency": meta_t.get("currency") or ctx["currency"], "locale": "eu" if eu else "us",
            "periods": _periods(value_cols), "columns": value_cols, "attributes": sorted({re.sub(r"#\d+$", "", c["key"]) for c in cols if c["measure"] == "attr"}), "rows": out_rows, "continued": cont}


def _periods(cols):
    seen, out = set(), []
    for c in cols:
        if c["period"] and c["key"] not in seen:
            seen.add(c["key"])
            out.append({"key": c["key"], "type": c["period_type"], "end": c["period"]})
    return out
