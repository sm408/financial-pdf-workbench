"""Tinkerer upload and PDF info endpoints (files land in the hidden Tinkerer workspace)."""

import posixpath
import time
from fastapi import File, UploadFile
from workbench.core import db
from workbench.parsing import pdf_tools as T
from workbench.parsing.pdf_parser import PDF_LOCK

from .helpers import _doc, _file, _new_doc, router
from .routes import TINKER_WS


def _tinker_ws():
    row = db.q("SELECT id FROM workspaces WHERE name=?", (TINKER_WS,))
    return row[0]["id"] if row else db.ex("INSERT INTO workspaces(name,created) VALUES(?,?)", (TINKER_WS, time.time()))


@router.post("/tinker/upload")
async def tinker_upload(files: list[UploadFile] = File(...)):
    """Store PDFs for tinkering (merge / reorder / unlock …) without parsing them."""
    ws, made, skipped = _tinker_ws(), [], []
    for f in files:
        data = await f.read()
        if not data.startswith(b"%PDF"):
            skipped.append({"name": f.filename, "reason": "not a PDF"})
            continue
        doc_id, name = _new_doc(data, ws, "", posixpath.basename(f.filename or "document.pdf"), stored=True, note="(Tinkerer)")
        made.append({"id": doc_id, "filename": name})
    return {"created": made, "skipped": skipped, "ws": ws}


@router.get("/docs/{doc_id}/pdfinfo")
def pdf_info(doc_id: str):
    """Basic PDF information: pages, metadata, encryption state."""
    _doc(doc_id)
    with PDF_LOCK:
        return T.info(_file(doc_id))
