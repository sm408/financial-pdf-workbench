"""Quick scan: drop a PDF or an image, pick a page, scan it (automatically, or with table areas you draw) and export it.

Files land in the hidden "Quick scan" workspace.  Scanning a page cuts it out into its own one-page document, so everything that
already works on documents (the parser, OCR for images and scans, the layout editor, finance/parsed exports) works on it unchanged.
"""

import os
import posixpath
import time

import pymupdf
from fastapi import File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from workbench.core import db
from workbench.parsing.pdf_parser import PDF_LOCK

from .tools.helpers import _doc, _file, _new_doc, router as _unused  # noqa: F401  (shared helpers; the router below is our own)
from fastapi import APIRouter

router = APIRouter(prefix="/api/scan")
SCAN_WS = "Quick scan"
IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif"}
MAX_BYTES = 60 * 1024 * 1024
KEEP_DAYS = 7


def scan_ws():
    """Id of the hidden 'Quick scan' workspace, created on first use."""
    row = db.q("SELECT id FROM workspaces WHERE name=?", (SCAN_WS,))
    return row[0]["id"] if row else db.ex("INSERT INTO workspaces(name,created) VALUES(?,?)", (SCAN_WS, time.time()))


def prune():
    """Delete quick-scan documents older than KEEP_DAYS (they are scratch files)."""
    from workbench.server.workspaces import _remove_doc_files
    ws = db.q("SELECT id FROM workspaces WHERE name=?", (SCAN_WS,))
    if not ws:
        return 0
    old = db.q("SELECT id FROM documents WHERE ws=? AND created<?", (ws[0]["id"], time.time() - KEEP_DAYS * 86400))
    for r in old:
        _remove_doc_files(r["id"])
        db.ex("DELETE FROM documents WHERE id=?", (r["id"],))
    return len(old)


def as_pdf(data, filename):
    """Bytes of a PDF for an uploaded PDF or image (images become a one-page PDF); raises HTTPException otherwise."""
    ext = posixpath.splitext(filename or "")[1].lower()
    if data.startswith(b"%PDF"):
        return data
    if ext in IMAGE_TYPES or data[:4] in (b"\x89PNG", b"\xff\xd8\xff\xe0", b"\xff\xd8\xff\xe1", b"RIFF") or data[:2] == b"BM":
        try:
            img = pymupdf.open(stream=data, filetype=ext.lstrip(".") or "png")
            pdf = img.convert_to_pdf()
            img.close()
            return pdf
        except Exception as e:
            raise HTTPException(400, f"could not read the image ({e})")
    raise HTTPException(400, "drop a PDF or an image (png, jpg, webp, tiff, bmp)")


@router.post("/upload")
async def upload(file: UploadFile = File(...), ocr_lang: str = Form("eng")):
    """Store a dropped PDF or image (not parsed yet) and say how many pages it has."""
    data = await file.read()
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "file too large (60 MB max)")
    prune()
    pdf = as_pdf(data, file.filename)
    with PDF_LOCK:
        d = pymupdf.open(stream=pdf, filetype="pdf")
        if d.needs_pass:
            raise HTTPException(423, "This PDF is password protected: unlock it in the Tinkerer first")
        pages = len(d)
        d.close()
    stem = posixpath.splitext(posixpath.basename(file.filename or "scan"))[0] or "scan"
    doc_id, name = _new_doc(pdf, scan_ws(), "", stem + ".pdf", ocr_lang, note="(Quick scan source)", stored=True)
    return {"id": doc_id, "filename": name, "pages": pages, "image": not data.startswith(b"%PDF")}


class ScanBody(BaseModel):
    """Which page of an uploaded file to scan, and the OCR language for scanned pages."""
    page: int = 1
    ocr_lang: str = "eng"


@router.post("/{doc_id}/scan")
async def scan_page(doc_id: str, body: ScanBody):
    """Cut one page out of an uploaded file into its own document and parse it. Returns the new document id (poll /api/docs/{id})."""
    src = _doc(doc_id)
    with PDF_LOCK:
        d = pymupdf.open(_file(doc_id))
        if not 1 <= body.page <= len(d):
            raise HTTPException(400, f"page must be 1-{len(d)}")
        one = pymupdf.open()
        one.insert_pdf(d, from_page=body.page - 1, to_page=body.page - 1)
        data = one.tobytes(garbage=3, deflate=True)
        d.close()
        one.close()
    stem = posixpath.splitext(src["filename"])[0]
    child, name = _new_doc(data, src["ws"], "", f"{stem} p{body.page}.pdf", body.ocr_lang, note="(Quick scan)")
    return {"id": child, "filename": name, "page": body.page}


@router.delete("/{doc_id}")
def delete_scan(doc_id: str):
    """Remove a scratch document created by Quick scan."""
    from workbench.server.workspaces import _remove_doc_files
    d = _doc(doc_id)
    ws = db.q("SELECT name FROM workspaces WHERE id=?", (d["ws"],))
    if not ws or ws[0]["name"] != SCAN_WS:
        raise HTTPException(400, "not a quick-scan document")
    _remove_doc_files(doc_id)
    db.ex("DELETE FROM documents WHERE id=?", (doc_id,))
    return {"ok": True}
