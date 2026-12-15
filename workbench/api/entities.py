"""Entities: group filings by company, and serve master tables merged across years."""
import difflib
import io
import json
import os
import re
import time
from collections import defaultdict

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from pydantic import BaseModel

from workbench.finance import consolidate
from workbench.core import db
from workbench.api import finance as finance_api
from workbench.core import search
from workbench.finance import structure

router = APIRouter(prefix="/api")
_cache = {}      # (doc_id, result mtime, corrections signature) -> structured doc


def report_type(meta, doc):
    """Classify a document as annual / interim / other from its detected type."""
    t = ((meta.get("document") or {}).get("type") or "").lower()
    if re.search(r"10-k|20-f|40-f|annual", t):
        return "annual"
    if re.search(r"10-q|interim|half|quarter", t):
        return "interim"
    if "release" in t:
        return "release"
    types = {c["period_type"] for tb in doc["tables"] for c in tb["columns"] if c.get("period_type")}
    return "interim" if types & {"Q", "H", "9M"} and "FY" not in types else "annual"


LEGAL = re.compile(r"\b(inc|incorporated|corp|corporation|ltd|limited|plc|llc|co|company|pt|tbk|persero|gmbh|ag|sa|nv|holdings?|group|the)\b\.?", re.I)


def _norm_name(name):
    return re.sub(r"[^a-z0-9]+", " ", LEGAL.sub(" ", (name or "").lower())).strip()


def resolve_entity(meta, filename):
    """One key per company: a detected ticker anchors it and remembers the company name as an alias, so later documents that only
    carry the name (no ticker on the cover) join the same entity instead of creating a look-alike."""
    ent, ids = meta.get("entity") or {}, meta.get("identifiers") or {}
    nn = _norm_name(ent.get("name")) if ent.get("confidence", 0) >= 0.6 else ""
    if ids.get("ticker"):
        key = ids["ticker"].upper()
        if nn:
            db.ex("INSERT OR REPLACE INTO entity_alias(alias, entity) VALUES(?,?)", (nn, key))
        return key
    if nn:
        hit = db.q("SELECT entity FROM entity_alias WHERE alias=?", (nn,))
        if hit:
            return hit[0]["entity"]
        close = difflib.get_close_matches(nn, [r["alias"] for r in db.q("SELECT alias FROM entity_alias")], n=1, cutoff=0.9)
        if close:
            return db.q("SELECT entity FROM entity_alias WHERE alias=?", (close[0],))[0]["entity"]
    return structure.entity_key(meta, filename)


def index_document(doc_id, result=None):
    """Record entity / fiscal year / period end / report type for a parsed document (a manually assigned entity is kept)."""
    row = db.q("SELECT * FROM documents WHERE id=?", (doc_id,))
    path = os.path.join(db.RESULTS, doc_id + ".json")
    if not row or not os.path.exists(path):
        return
    if result is None:
        with open(path, encoding="utf-8") as f:
            result = json.load(f)
    meta = result.get("meta") or {}
    per = meta.get("periods") or {}
    d = structure.build(dict(result, filename=row[0]["filename"]), None, True)
    try:
        search.index_doc(doc_id, d)
    except Exception as ex:
        db.log(f"search index failed: {ex}", "warn", "event", doc_id)
    manual = row[0].get("entity_src") in ("manual", "ingest") and row[0].get("entity")
    ent = row[0]["entity"] if manual else resolve_entity(meta, row[0]["filename"])
    fy = per.get("fiscal_year")
    pe = d["document"]["period_end"]
    db.ex("UPDATE documents SET entity=?, entity_src=?, fiscal_year=?, period_end=?, report_type=? WHERE id=?",
          (ent, row[0].get("entity_src") if manual else "auto", fy, pe,
           row[0]["report_type"] if row[0].get("entity_src") == "ingest" and row[0].get("report_type") else report_type(meta, d), doc_id))


def structured(doc_id):
    """Return the cached finance document for a filing, rebuilt when the result file or its corrections change."""
    p = os.path.join(db.RESULTS, doc_id + ".json")
    sig = (doc_id, os.path.getmtime(p), tuple(i for i, _ in finance_api.corrections_for(doc_id)))
    if sig not in _cache:
        for k in [k for k in _cache if k[0] == doc_id]:
            _cache.pop(k)
        _cache[sig] = finance_api.structured(doc_id)
    return _cache[sig]


def reindex():
    """Assign an entity key to every parsed document that has none; returns the number updated."""
    n = 0
    for r in db.q("SELECT id FROM documents WHERE (entity IS NULL OR entity='')"):
        if os.path.exists(os.path.join(db.RESULTS, r["id"] + ".json")):
            index_document(r["id"])
            n += 1
    return n


def filings(entity):
    """List an entity's parsed filings, newest period first."""
    rows = db.q("SELECT * FROM documents WHERE entity=? ORDER BY COALESCE(period_end,'') DESC, created DESC", (entity,))
    return [r for r in rows if os.path.exists(os.path.join(db.RESULTS, r["id"] + ".json"))]


def tables_index(entity):
    """Index an entity's tables across filings by table key, with the filings and periods each appears in."""
    idx = defaultdict(lambda: {"filings": [], "periods": set()})
    for f in filings(entity):
        doc = structured(f["id"])
        for t in doc["tables"]:
            e = idx[t["table_key"]]
            e.update(statement=t["statement"], title=e.get("title") or t["title"], page=t["page"])
            e["filings"].append({"doc_id": f["id"], "fiscal_year": f["fiscal_year"]})
            e["periods"].update(p["key"] for p in t["periods"])
    return idx


def master(entity, table_key):
    """Consolidate one table across all of an entity's filings into a master table (restatements tracked)."""
    items = []
    for f in filings(entity):
        doc = structured(f["id"])
        t = next((x for x in doc["tables"] if x["table_key"] == table_key), None)
        if t:
            items.append(({"doc_id": f["id"], "fiscal_year": f["fiscal_year"], "period_end": f["period_end"], "file": f["filename"]}, t))
    if not items:
        raise HTTPException(404, "no such table for this entity")
    return consolidate.merge_tables(items)


@router.get("/entities")
async def list_entities():
    """List entities with filing counts, fiscal years and latest period."""
    await run_in_threadpool(reindex)
    return db.q("""SELECT entity AS key, COUNT(*) AS filings, GROUP_CONCAT(DISTINCT fiscal_year) AS years, MAX(period_end) AS latest,
                   GROUP_CONCAT(DISTINCT report_type) AS types FROM documents WHERE entity IS NOT NULL AND entity<>'' GROUP BY entity ORDER BY entity""")


class EntityBody(BaseModel):
    """Request body for manually setting a document's entity key."""
    key: str


@router.patch("/docs/{doc_id}/entity")
async def set_entity(doc_id: str, body: EntityBody):
    """Manually assign a document to an entity (the choice survives auto re-indexing)."""
    key = re.sub(r"[^A-Za-z0-9._-]+", "-", body.key.strip()).upper().strip("-")
    if not key:
        raise HTTPException(400, "entity key required")
    if not db.q("SELECT 1 FROM documents WHERE id=?", (doc_id,)):
        raise HTTPException(404, "document not found")
    db.ex("UPDATE documents SET entity=?, entity_src='manual' WHERE id=?", (key, doc_id))
    if os.path.exists(os.path.join(db.RESULTS, doc_id + ".json")):
        await run_in_threadpool(index_document, doc_id)
    return {"entity": key}


@router.post("/entities/reindex")
async def reindex_all():
    """Re-run entity detection for all auto-assigned documents (tickers first, then name-only)."""
    docs = db.q("SELECT id FROM documents WHERE entity_src IS NULL OR entity_src='auto'")
    # two passes: tickers first (they create the aliases), then name-only documents
    for d in sorted(docs, key=lambda r: 0):
        db.ex("UPDATE documents SET entity=NULL WHERE id=?", (d["id"],))
    n = await run_in_threadpool(reindex)
    for d in docs:
        db.ex("UPDATE documents SET entity=NULL WHERE id=?", (d["id"],))
    return {"indexed": n + await run_in_threadpool(reindex)}


@router.get("/entities/{key}")
async def entity_overview(key: str):
    """Overview of one entity: its filings and the tables available for consolidation."""
    fl = filings(key)
    if not fl:
        raise HTTPException(404, "unknown entity")
    idx = await run_in_threadpool(tables_index, key)
    order = {"BS": 0, "IS": 1, "CI": 2, "CF": 3, "EQ": 4}
    tabs = [{"table_key": k, "statement": v["statement"], "title": v["title"], "filings": len(v["filings"]), "periods": len(v["periods"])} for k, v in idx.items()]
    tabs.sort(key=lambda t: (order.get(t["table_key"].split(".")[1] if "." in t["table_key"] else "", 9), -t["filings"], t["table_key"]))
    return {"key": key, "filings": [{"doc_id": f["id"], "file": f["filename"], "fiscal_year": f["fiscal_year"], "period_end": f["period_end"], "type": f["report_type"], "pages": f["pages"]} for f in fl],
            "tables": tabs}


@router.get("/entities/{key}/tables/{table_key}")
async def entity_master(key: str, table_key: str, format: str = "master"):
    """Master table for one entity table, as rows (`master`) or tidy facts (`facts`)."""
    m = await run_in_threadpool(master, key, table_key)
    return consolidate.master_facts(m, key) if format == "facts" else m


@router.get("/entities/{key}/master.xlsx")
async def entity_xlsx(key: str, all: bool = False):
    """Excel workbook of an entity's master tables (statements only unless `all`)."""
    idx = await run_in_threadpool(tables_index, key)
    keys = [k for k, v in idx.items() if all or v["statement"] != "table"]
    masters = [await run_in_threadpool(master, key, k) for k in keys]
    wb = Workbook()
    ov = wb.active
    ov.title = "Overview"
    ov["A1"], ov["A1"].font = f"{key} — master tables across years", Font(bold=True, size=14)
    head = PatternFill("solid", fgColor="1F2937")
    for j, h in enumerate(("Table", "Statement", "Periods", "Filings", "Rows", "Restated cells"), 1):
        c = ov.cell(row=3, column=j, value=h)
        c.fill, c.font = head, Font(bold=True, color="FFFFFF")
    for i, m in enumerate(masters, 4):
        for j, v in enumerate((m["table_key"], m["statement"], m["stats"]["periods"], m["stats"]["filings"], m["stats"]["rows"], m["stats"]["restated_cells"]), 1):
            ov.cell(row=i, column=j, value=v)
    for m in masters:
        ws = wb.create_sheet(re.sub(r"[\[\]:*?/\\]", "-", m["table_key"])[:31])
        ws["A1"], ws["A1"].font = f"{m['table_key']} — {m['title']}", Font(bold=True, size=13)
        ws["A2"] = f"{m['currency'] or ''} {m['units'] or 'reported units'} · newest filing wins; orange = restated vs an older filing".strip()
        for j, p in enumerate(m["periods"]):
            c = ws.cell(row=4, column=3 + j, value=p["key"])
            c.fill, c.font, c.alignment = head, Font(bold=True, color="FFFFFF"), Alignment(horizontal="center")
        ws.cell(row=4, column=1, value="Line item").fill, ws.cell(row=4, column=2, value="Concept").fill = head, head
        ws.cell(row=4, column=1).font = ws.cell(row=4, column=2).font = Font(bold=True, color="FFFFFF")
        orange = PatternFill("solid", fgColor="FDE9C9")
        for i, r in enumerate(m["rows"], 5):
            lab = ws.cell(row=i, column=1, value=r["label"])
            lab.alignment = Alignment(indent=r["level"] - 1)
            lab.font = Font(bold=r["kind"] != "line", italic=r["legacy"])
            ws.cell(row=i, column=2, value=r["concept"])
            for j, p in enumerate(m["periods"]):
                c = r["values"].get(p["key"])
                if c is not None:
                    cell = ws.cell(row=i, column=3 + j, value=c["v"])
                    cell.number_format = '#,##0.##;(#,##0.##);"–"'
                    if c.get("restated"):
                        cell.fill = orange
        ws.freeze_panes = "C5"
        ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 50, 22
    buf = io.BytesIO()
    wb.save(buf)
    return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{key}-master.xlsx"'})
