"""Structured finance endpoints: finance.json (with user corrections applied), corrections CRUD, concepts, Excel export."""
import json
import os
import time

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel

from workbench.finance import concepts
from workbench.core import db
from workbench.exports import finance_xlsx as export_finance
from workbench.core import search
from workbench.finance import structure
from workbench.parsing.pdf_parser import confidence

router = APIRouter(prefix="/api")
OPS = {"set_value", "set_label", "set_row", "delete_row", "add_row", "set_column", "set_table", "delete_table",
       "merge_tables", "unmerge_table", "split_table", "delete_column", "merge_columns", "merge_rows", "set_supporting", "clear_supporting", "mark_table"}
STRUCTURAL = {"merge_tables", "unmerge_table", "split_table", "delete_table", "set_supporting", "clear_supporting", "mark_table"}


def _result(doc_id):
    rows = db.q("SELECT * FROM documents WHERE id=?", (doc_id,))
    if not rows:
        raise HTTPException(404, "document not found")
    path = os.path.join(db.RESULTS, doc_id + ".json")
    if not os.path.exists(path):
        raise HTTPException(409, f"document is {rows[0]['status']} and has no parsed result yet")
    with open(path, encoding="utf-8") as f:
        result = json.load(f)
    result.setdefault("filename", rows[0]["filename"])
    return confidence.ensure(result)


def corrections_for(doc_id):
    """Active user corrections for a document, oldest first, as (id, op) pairs."""
    return [(r["id"], json.loads(r["op"])) for r in db.q("SELECT id, op FROM corrections WHERE doc=? AND active=1 ORDER BY id", (doc_id,))]


def structured(doc_id, raw=False, check=True):
    """Build the finance document for a parsed PDF; `raw` skips corrections, `check` runs validation."""
    corr = [] if raw else corrections_for(doc_id)
    doc = structure.build(_result(doc_id), None, check, corr or None)
    doc["document"]["corrections"] = len(corr)
    return doc


@router.get("/docs/{doc_id}/table-crops")
async def table_crops(doc_id: str):
    """Where every table sits on its page(s), keyed by the table's anchor (page, position, title signature): the PDF crop view. Kept out of finance.json."""
    def go():
        d = structure.build(_result(doc_id), None, False, corrections_for(doc_id) or None, geometry=True)
        return [{"anchor": t["anchor"], "table_id": t["table_id"], "crops": t.get("crops") or []} for t in d["tables"]]
    return await run_in_threadpool(go)


@router.get("/docs/{doc_id}/finance.json")
async def finance_json(doc_id: str, table: str = "", format: str = "records", checks: bool = True, raw: bool = False):
    """One record per row, hierarchy levels 1-4, column dimensions, standard table ids, validation. No geometry.
    format=records | facts (tidy long format). table=<table_id> returns one table. raw=1 ignores user corrections."""
    doc = await run_in_threadpool(structured, doc_id, raw, checks)
    if table:
        doc["tables"] = [t for t in doc["tables"] if table in (t["table_id"], t["table_key"])]
        if not doc["tables"]:
            raise HTTPException(404, "no such table_id")
    return structure.facts(doc) if format == "facts" else doc


@router.get("/docs/{doc_id}/finance.xlsx")
async def finance_xlsx(doc_id: str):
    """Download the finance tables of a document as an Excel workbook."""
    doc = await run_in_threadpool(structured, doc_id)
    data = await run_in_threadpool(export_finance.build, doc)
    name = os.path.splitext(doc["document"]["file"] or "document")[0] + "-finance.xlsx"
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


class Ops(BaseModel):
    """Request body: a list of correction operations."""
    ops: list[dict]


@router.get("/docs/{doc_id}/corrections")
def list_corrections(doc_id: str):
    """List the active corrections of a document."""
    return [{"id": i, **op} for i, op in corrections_for(doc_id)]


@router.post("/docs/{doc_id}/corrections")
async def add_corrections(doc_id: str, body: Ops):
    """Append edits. Returns the tables the edits touched, rebuilt and re-validated."""
    _result(doc_id)
    bad = [o for o in body.ops if o.get("op") not in OPS or not o.get("table")]
    if bad:
        raise HTTPException(400, f"invalid operation: {bad[0]}")
    ids = [db.ex("INSERT INTO corrections(doc,ts,op) VALUES(?,?,?)", (doc_id, time.time(), json.dumps(o))) for o in body.ops]
    db.log(f"Edited {len(body.ops)} item(s) in {body.ops[0]['table']}", "info", "event", doc_id)
    doc = await run_in_threadpool(structured, doc_id)
    await run_in_threadpool(search.index_doc, doc_id, doc)
    touched = {o["table"] for o in body.ops} | {o["table_id"] for o in body.ops if o.get("table_id")}
    if any(o["op"] in STRUCTURAL for o in body.ops):             # tables appeared / disappeared: send everything
        return {"ids": ids, "reload": True, "tables": doc["tables"], "summary": doc["summary"], "corrections": doc["document"]["corrections"]}
    return {"ids": ids, "tables": [t for t in doc["tables"] if t["table_id"] in touched or t["table_key"] in touched],
            "summary": doc["summary"], "corrections": doc["document"]["corrections"]}


@router.delete("/docs/{doc_id}/corrections")
async def undo_corrections(doc_id: str, last: bool = False, cid: int | None = None):
    """Undo the last edit (last=1), one edit (cid=), or all edits."""
    if cid is not None:
        db.ex("UPDATE corrections SET active=0 WHERE doc=? AND id=?", (doc_id, cid))
    elif last:
        row = db.q("SELECT id FROM corrections WHERE doc=? AND active=1 ORDER BY id DESC LIMIT 1", (doc_id,))
        if row:
            db.ex("UPDATE corrections SET active=0 WHERE id=?", (row[0]["id"],))
    else:
        db.ex("UPDATE corrections SET active=0 WHERE doc=?", (doc_id,))
    doc = await run_in_threadpool(structured, doc_id)
    await run_in_threadpool(search.index_doc, doc_id, doc)
    return doc


@router.get("/concepts")
def list_concepts():
    """All standard concept names the structurer can assign."""
    return sorted({c for c, _, _ in concepts._C})


# ---------------------------------------------------------------------------------------------- page layouts (draw the grid yourself)
class LayoutBody(BaseModel):
    """Request body: manually drawn table regions for a page."""
    tables: list[dict]


def _page_tables(doc_id, page):
    res = _result(doc_id)
    if not 1 <= page <= len(res["pages"]):
        raise HTTPException(404, "no such page")
    return res["pages"][page - 1]


def _check_idle(doc_id):
    st = db.q("SELECT status FROM documents WHERE id=?", (doc_id,))[0]["status"]
    if st in ("queued", "parsing"):
        raise HTTPException(409, "the document is being parsed — wait for it to finish")


@router.get("/docs/{doc_id}/layout/{page}")
async def get_layout(doc_id: str, page: int):
    """Tables on a page with column / row lines to start from (the saved drawing if there is one, else guessed from the white gaps)."""
    from workbench.parsing import fitz_helpers
    pg = _page_tables(doc_id, page)
    saved = db.q("SELECT spec FROM layout_overrides WHERE doc=? AND page=?", (doc_id, page))
    spec = json.loads(saved[0]["spec"]) if saved else None
    return await run_in_threadpool(fitz_helpers.layout, doc_id, page, pg, spec)


@router.put("/docs/{doc_id}/layout/{page}")
async def put_layout(doc_id: str, page: int, body: LayoutBody):
    """Save the lines you drew (per table) and re-parse this page with them. Re-parsing the whole document keeps them."""
    from workbench.core import jobs
    _page_tables(doc_id, page)
    _check_idle(doc_id)
    old = db.q("SELECT spec FROM layout_overrides WHERE doc=? AND page=?", (doc_id, page))
    tables = json.loads(old[0]["spec"])["tables"] if old else []
    for t in body.tables:
        bb = t.get("bbox")
        if not bb or len(bb) != 4:
            raise HTTPException(400, "each table needs a bbox [x0, y0, x1, y1]")
        tables = [x for x in tables if max(abs(a - b) for a, b in zip(x["bbox"], bb)) > 6] + [t]
    db.ex("INSERT OR REPLACE INTO layout_overrides(doc,page,spec,ts) VALUES(?,?,?,?)", (doc_id, page, json.dumps({"tables": tables}), time.time()))
    await run_in_threadpool(jobs.reparse_pages, doc_id, [page])
    return {"ok": True, "page": page}


@router.delete("/docs/{doc_id}/layout/{page}")
async def reset_layout(doc_id: str, page: int):
    """Discard a page's manual layout and re-parse it automatically."""
    from workbench.core import jobs
    _page_tables(doc_id, page)
    _check_idle(doc_id)
    db.ex("DELETE FROM layout_overrides WHERE doc=? AND page=?", (doc_id, page))
    await run_in_threadpool(jobs.reparse_pages, doc_id, [page])
    return {"ok": True, "page": page}


class Pages(BaseModel):
    """Request body: a list of page numbers."""
    pages: list[int]


@router.post("/docs/{doc_id}/reparse-pages")
async def reparse_pages(doc_id: str, body: Pages):
    """Re-parse only these pages (your drawn layouts apply). Everything else keeps its parse."""
    from workbench.core import jobs
    _result(doc_id)
    _check_idle(doc_id)
    if not body.pages or len(body.pages) > 60:
        raise HTTPException(400, "give 1-60 page numbers")
    try:
        stats = await run_in_threadpool(jobs.reparse_pages, doc_id, body.pages)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True, "pages": sorted(set(body.pages)), "stats": stats}


class Box(BaseModel):
    """Request body: a bounding box on a page."""
    bbox: list[float]


@router.post("/docs/{doc_id}/layout/{page}/guess")
async def guess_lines(doc_id: str, page: int, body: Box):
    """Column / row lines detected inside an area of the page (starting point for the layout editor)."""
    from workbench.parsing import fitz_helpers
    _page_tables(doc_id, page)
    if len(body.bbox) != 4:
        raise HTTPException(400, "bbox needs 4 numbers")
    return await run_in_threadpool(fitz_helpers.guess, doc_id, page, body.bbox)
