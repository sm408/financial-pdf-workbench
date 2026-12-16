"""Assemble the finance document: entity key, structured tables, multi-page continuations."""

import re
from collections import Counter
from workbench.finance import breakdown
from workbench.finance import concepts

from .columns import parse_date, slug
from .tables import build_table
from .tables import expose_figure_columns
from .selection import demote_strays
from .corrections import _append, _continues, apply_corrections


# ---------------------------------------------------------------------------------------------------- document
def entity_key(meta, filename):
    """Entity key for a document: ticker, else company name, else file name."""
    ent, ids = (meta or {}).get("entity") or {}, (meta or {}).get("identifiers") or {}
    if ids.get("ticker"):
        return ids["ticker"].upper()
    name = ent.get("name") if ent.get("confidence", 0) >= 0.6 else None
    base = name or re.sub(r"[-_ ]*(19|20)\d{2}.*$|[-_ ]*(annual|financial|report|audited).*$", "", filename.rsplit(".", 1)[0], flags=re.I)
    base = re.sub(r"\b(inc|incorporated|corp|corporation|ltd|limited|plc|llc|co|company|pt|tbk|persero|gmbh|ag|sa|nv)\b\.?", " ", base, flags=re.I)
    return (re.sub(r"[^A-Za-z0-9]+", "-", base).strip("-").upper() or "ENTITY")[:24]


def build(result, entity=None, check=True, corrections=None, geometry=False):
    """Build the finance document (tables, checks, corrections applied) from a parse result."""
    meta = result.get("meta") or {}
    per, cur, lang = meta.get("periods") or {}, meta.get("currencies") or {}, (meta.get("language") or {}).get("primary")
    fye = parse_date(per.get("period_end") or "")
    ekey = entity or entity_key(meta, result.get("filename", ""))
    ctx = {"lang": lang, "fye": fye, "currency": cur.get("reporting")}
    tables, ids = [], Counter()
    parent_note = None                                            # section of the report that holds the parent-company-only statements
    tracker = breakdown.NoteTracker()                             # which numbered note each table sits in
    for p in result["pages"]:
        for b in p["blocks"]:
            if b["type"] == "text":
                tracker.feed(b, p["page"])
                m = PARENT_HEAD.match((b.get("text") or "").strip())
                if m:
                    parent_note = m.group(1)
                else:
                    m2 = re.match(r"(\d{1,3})\.\s+[A-ZÄÖÜ]", (b.get("text") or "").strip())
                    if m2 and parent_note and m2.group(1) != parent_note:
                        parent_note = None
                continue
            if b["type"] != "table" or len(b["rows"]) < 2:
                continue
            t = build_table(b, ctx)
            t["basis"] = next((n for n, rx in concepts.BASIS if n != "consolidated" and re.search(rx, t["title"], re.I)), None) or ("parent" if parent_note else None)
            t["page"] = p["page"]
            t["parse_confidence"] = b.get("conf")      # how much to trust the *parsing* of this table (0-1); see parsing/pdf_parser/confidence.py
            t["crops"] = [{"page": p["page"], "bbox": [round(v, 1) for v in b["bbox"]], "w": p["width"], "h": p["height"]}]      # where it is on the page: the PDF crop view
            t["note"] = tracker.for_table(p["page"])
            tables.append(t)
    tables = merge_continuations(tables)
    per_page = Counter()
    for t in tables:                                              # a stable handle on each table: survives re-parsing, unlike ids
        first = next((r["label"] for r in t["rows"] if r["label"]), "")
        t["anchor"] = {"page": t["page"], "ord": per_page[t["page"]], "sig": slug(t["title"] or first, 40)}
        per_page[t["page"]] += 1
    tables = demote_strays(tables, [op for _cid, op in (corrections or []) if op.get("op") == "mark_table"])
    for t in sorted(tables, key=lambda x: not x.get("_primary")):   # the chosen statement takes the plain id (CF), look-alikes get -2, -3
        code = concepts.statement_code(t["statement"])
        basis = t.pop("basis", None)
        if basis:
            t["basis"] = basis
        if code:
            tid = f"{ekey}.{code}" + (f".{basis}" if basis else "")
        else:
            first = next((r["label"] for r in t["rows"] if r["label"]), "")
            tid = f"{ekey}.TBL.{slug(t['title'] or first)}"
        ids[tid] += 1
        t.update(table_id=tid if ids[tid] == 1 else f"{tid}-{ids[tid]}", table_key=tid, checks=[])
    for t in tables:
        for flag in ("_primary", "_forced", "_latent"):
            t.pop(flag, None)
        expose_figure_columns(t)
    doc = {"file": result.get("filename"), "entity": {"key": ekey, "name": (meta.get("entity") or {}).get("name"), "identifiers": meta.get("identifiers") or {}},
           "fiscal_year": per.get("fiscal_year"), "period_end": fye.isoformat() if fye else None, "currency": cur.get("reporting"),
           "scale": (meta.get("scale") or {}).get("primary"), "language": lang, "country": (meta.get("country") or {}).get("name")}
    order = {"BS": 0, "IS": 1, "CI": 2, "CF": 3, "EQ": 4}      # primary statements first, then everything else by page
    tables.sort(key=lambda t: (order.get(t["table_key"].split(".")[1] if t["table_key"].count(".") >= 1 else "", 9), t["page"]))
    out = {"schema": "finance-json/1", "document": doc, "tables": tables,
           "summary": {"tables": len(tables), "statements": dict(Counter(t["statement"] for t in tables))}}
    if corrections:
        apply_corrections(out, corrections)
    aside = []                  # note linking and the accounting checks reason over periods: figures under other headings sit them out
    for t in out["tables"]:
        for r in t["rows"]:
            extra = {k: r["values"].pop(k) for k in [k for k in r["values"] if k.startswith("col:")]}
            if extra:
                aside.append((r, extra))
    breakdown.link(out, corrections)                              # supporting note tables folded under main-statement lines
    if not geometry:                                              # finance.json carries no coordinates; /table-crops asks for them
        for t in out["tables"]:
            t.pop("crops", None)
    if check:
        from workbench.finance import validate
        validate.validate(out)
    for r, extra in aside:
        r["values"].update(extra)
    return out


PARENT_HEAD = re.compile(r"^(\d{1,3})\.\s*(?:INFORMASI KEUANGAN ENTITAS INDUK|(?:SUPPLEMENTAL |CONDENSED )?FINANCIAL INFORMATION OF (?:THE )?PARENT|PARENT(?: COMPANY| ENTITY)?(?: ONLY)? FINANCIAL)", re.I)


def _right_of(a, t):
    """True if table t starts to the right of where table a ends on the same page (the other half of a spread)."""
    ca, ct = (a.get("crops") or [{}])[-1].get("bbox"), (t.get("crops") or [{}])[0].get("bbox")
    return bool(ca and ct) and ct[0] >= ca[2] - 8


def merge_continuations(tables):
    """A statement printed over several pages is one table: '(continued)' pages, or an untitled page whose columns repeat the balance sheet's."""
    out = []
    for t in tables:
        a = out[-1] if out else None
        nxt = bool(a) and t["page"] == a["pages"][-1] + 1
        right = bool(a) and t["page"] == a["pages"][-1] and _right_of(a, t)       # the facing page of a double-page spread
        why = _continues(a, t) if a and a["statement"] != "table" and (nxt or right) else None
        if why:
            _append(a, t, why)
            continue
        t["pages"] = [t["page"]]
        out.append(t)
    return out
