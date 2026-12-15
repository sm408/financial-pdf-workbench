"""Document endpoints: upload, list, metadata, results, page images, export, retry, cancel, delete."""

import io
import json
import os
import posixpath
import re
import time
import uuid
import zipfile
import pymupdf
from fastapi import File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response
from workbench.core import db
from workbench.core import jobs
from workbench.exports import parsed_xlsx as export_xlsx
from workbench.parsing.pdf_parser import PDF_LOCK, ocr_languages

from .core import MAX_BYTES, app
from .shared import _doc
from .workspaces import _remove_doc_files


# ---- documents -------------------------------------------------------------------------------
@app.get("/api/workspaces/{wid}/documents")
def documents(wid: int):
    """Documents in a workspace."""
    rows = db.q("SELECT * FROM documents WHERE ws=? ORDER BY folder, filename", (wid,))
    for r in rows:
        r["has_result"] = os.path.exists(os.path.join(db.RESULTS, r["id"] + ".json"))
        if r["status"] == "parsing" and r["id"] in jobs.PROGRESS:
            r["progress"] = jobs.PROGRESS[r["id"]]
    return rows


def _safe_folder(path):
    parts = [p for p in posixpath.normpath((path or "").replace("\\", "/")).split("/") if p not in ("", ".", "..")]
    return "/".join(parts[:-1])  # drop the filename, keep the directory the file came from


@app.post("/api/workspaces/{wid}/upload")
async def upload(wid: int, files: list[UploadFile] = File(...), paths: list[str] = Form(default=[]),
                 engine: str = Form("fast"), ocr_lang: str = Form("eng")):
    """Upload PDFs (optionally with folder paths) and queue them for parsing."""
    if not db.q("SELECT 1 FROM workspaces WHERE id=?", (wid,)):
        raise HTTPException(404, "workspace not found")
    langs = ocr_languages()
    parts = [x for x in ocr_lang.split("+") if x in langs]
    ocr_lang = "+".join(parts) or "eng"
    queued, skipped = [], []
    for i, f in enumerate(files):
        rel = paths[i] if i < len(paths) and paths[i] else f.filename
        name = posixpath.basename((rel or "").replace("\\", "/")) or f.filename or "document.pdf"
        data = await f.read()
        if not data.startswith(b"%PDF"):
            skipped.append({"name": name, "reason": "not a PDF"})
            continue
        if len(data) > MAX_BYTES:
            skipped.append({"name": name, "reason": "larger than 100 MB"})
            continue
        doc_id = uuid.uuid4().hex
        with open(os.path.join(db.FILES, doc_id + ".pdf"), "wb") as out:
            out.write(data)
        folder = _safe_folder(rel)
        db.ex("""INSERT INTO documents(id,ws,folder,filename,size,status,engine,created,ocr_lang)
                 VALUES(?,?,?,?,?,'queued',?,?,?)""", (doc_id, wid, folder, name, len(data), engine, time.time(), ocr_lang))
        db.log(f"Queued {posixpath.join(folder, name)} ({len(data) / 1024:.0f} KB)", "info", "event", doc_id, wid)
        jobs.enqueue(doc_id)
        queued.append(doc_id)
    return {"queued": queued, "skipped": skipped}


LANG_NAMES = {"eng": "English", "deu": "German", "fra": "French", "spa": "Spanish", "ita": "Italian", "por": "Portuguese", "nld": "Dutch",
              "chi_sim": "Chinese (Simplified)", "chi_tra": "Chinese (Traditional)", "jpn": "Japanese", "kor": "Korean", "rus": "Russian",
              "ara": "Arabic", "hin": "Hindi", "ces": "Czech", "pol": "Polish", "tur": "Turkish", "swe": "Swedish", "nor": "Norwegian",
              "dan": "Danish", "fin": "Finnish", "ell": "Greek", "heb": "Hebrew", "tha": "Thai", "vie": "Vietnamese", "ind": "Indonesian"}


@app.get("/api/ocr-languages")
def ocr_langs():
    """OCR languages installed for Tesseract."""
    return [{"code": c, "name": LANG_NAMES.get(c, c)} for c in ocr_languages()]


@app.get("/api/docs/{doc_id}/meta")
def doc_meta_info(doc_id: str):
    """Extracted metadata of a parsed document."""
    d = _doc(doc_id)
    if not os.path.exists(os.path.join(db.RESULTS, doc_id + ".json")):
        raise HTTPException(409, f"document is {d['status']} and has no parsed result yet")
    with open(os.path.join(db.RESULTS, doc_id + ".json"), encoding="utf-8") as f:
        return json.load(f).get("meta", {})


@app.get("/api/docs/{doc_id}")
def doc_meta(doc_id: str):
    """Database record of a document."""
    return _doc(doc_id)


@app.get("/api/docs/{doc_id}/result")
def doc_result(doc_id: str):
    """Full parse result JSON of a document."""
    d = _doc(doc_id)
    path = os.path.join(db.RESULTS, doc_id + ".json")
    if not os.path.exists(path):
        raise HTTPException(409, f"document is {d['status']} and has no parsed result yet")
    return FileResponse(path, media_type="application/json", headers={"X-Result-Stale": "0" if d["status"] == "done" else "1"})


@app.get("/api/docs/{doc_id}/export.xlsx")
async def export_xlsx_route(doc_id: str, types: str = "", pages: str = ""):
    """Download a document's parsed tables as Excel, optionally filtered by region type and pages."""
    d = _doc(doc_id)
    if not os.path.exists(os.path.join(db.RESULTS, doc_id + ".json")):
        raise HTTPException(409, f"document is {d['status']} and has no parsed result yet")
    with open(os.path.join(db.RESULTS, doc_id + ".json"), encoding="utf-8") as f:
        result = json.load(f)
    rng = tuple(int(x) for x in pages.split("-")) if re.fullmatch(r"\d+-\d+", pages) else None
    data, n = await run_in_threadpool(export_xlsx.build, result, set(filter(None, types.split(","))) or None, rng)
    if not n:
        raise HTTPException(404, "no tables to export")
    name = os.path.splitext(d["filename"])[0] + "-tables.xlsx"
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "X-Table-Count": str(n)})


@app.get("/api/docs/{doc_id}/pdf")
def doc_pdf(doc_id: str):
    """Stream the original PDF."""
    d = _doc(doc_id)
    return FileResponse(os.path.join(db.FILES, doc_id + ".pdf"), media_type="application/pdf", filename=d["filename"],
                        content_disposition_type="inline")


def _render(doc_id, n, zoom):
    with PDF_LOCK:
        doc = pymupdf.open(os.path.join(db.FILES, doc_id + ".pdf"))
        if not 1 <= n <= len(doc):
            return None
        return doc[n - 1].get_pixmap(matrix=pymupdf.Matrix(zoom, zoom)).tobytes("png")


@app.get("/api/docs/{doc_id}/page/{n}.png")
async def page_image(doc_id: str, n: int, zoom: float = 1.6):
    """Render a page to PNG (cached; zoom 0.5-4)."""
    _doc(doc_id)
    zoom = min(max(zoom, 0.5), 4)
    cache = os.path.join(db.CACHE, f"{doc_id}_{n}_{zoom:.1f}.png")
    if not os.path.exists(cache):
        png = await run_in_threadpool(_render, doc_id, n, zoom)
        if png is None:
            raise HTTPException(404, "no such page")
        with open(cache, "wb") as f:
            f.write(png)
    return FileResponse(cache, media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})


@app.delete("/api/docs/{doc_id}")
def delete_doc(doc_id: str):
    """Delete a document and its files."""
    d = _doc(doc_id)
    jobs.cancel(doc_id)
    _remove_doc_files(doc_id)
    db.ex("DELETE FROM documents WHERE id=?", (doc_id,))
    db.log(f"Deleted {posixpath.join(d['folder'], d['filename'])}", "warn", "event", None, d["ws"])
    return {"ok": True}


@app.post("/api/docs/{doc_id}/retry")
def retry(doc_id: str):
    """Re-queue a failed or finished document."""
    d = _doc(doc_id)
    if d["status"] in ("queued", "parsing"):
        raise HTTPException(409, "already in the queue")
    db.ex("UPDATE documents SET status='queued', error=NULL, done_pages=0, created=? WHERE id=?", (time.time(), doc_id))
    db.log(f"Re-queued {posixpath.join(d['folder'], d['filename'])}", "info", "event", doc_id, d["ws"])
    jobs.enqueue(doc_id)
    return {"ok": True}


@app.post("/api/docs/{doc_id}/cancel")
def cancel(doc_id: str):
    """Cancel a queued or running parse."""
    _doc(doc_id)
    return {"ok": jobs.cancel(doc_id)}


@app.get("/api/workspaces/{wid}/export.zip")
def export_zip(wid: int):
    """Download all parsed documents of a workspace as a zip."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for d in db.q("SELECT * FROM documents WHERE ws=? AND status='done'", (wid,)):
            p = os.path.join(db.RESULTS, d["id"] + ".json")
            if os.path.exists(p):
                z.write(p, posixpath.join(d["folder"], os.path.splitext(d["filename"])[0] + ".json"))
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="workspace-{wid}.zip"'})
