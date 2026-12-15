"""Tinkerer endpoints: edit pages, merge, split, unlock, version history and revert."""

import os
import time
from fastapi import HTTPException
from fastapi.concurrency import run_in_threadpool
from workbench.core import db
from workbench.parsing import pdf_tools as T

from .helpers import _clean_name, _doc, _file, _guard, _new_doc, _overwrite, _pdf_response, router
from .models import EditBody, MergeBody, PwBody, RevertBody, SplitBody


# ----------------------------------------------------------------------------- routes
@router.post("/docs/{doc_id}/edit")
async def edit(doc_id: str, body: EditBody):
    """Apply page operations to a PDF and save, save-as or download."""
    d = _doc(doc_id)

    def run():
        doc = T.open_pdf(_file(doc_id), body.password)
        log = T.apply_ops(doc, body.ops)
        data = T.save_bytes(doc, protect={"user_pw": body.protect} if body.protect else None)
        doc.close()
        return data, log
    data, log = await run_in_threadpool(_guard, run)
    note = "; ".join(log) or "edited"
    if body.mode == "download":
        return _pdf_response(data, _clean_name(body.name, os.path.splitext(d["filename"])[0] + " (edited).pdf"))
    if body.mode == "save":
        _overwrite(d, data, note)
        return {"id": doc_id, "mode": "save", "summary": log}
    name = _clean_name(body.name, os.path.splitext(d["filename"])[0] + " (edited).pdf")
    new_id, name = _new_doc(data, body.ws or d["ws"], d["folder"], name, d.get("ocr_lang") or "eng", f"from {d['filename']} — {note}",
                            stored=d.get("engine") == "tinker")
    return {"id": new_id, "filename": name, "mode": "save_as", "summary": log}


@router.get("/docs/{doc_id}/pages")
async def page_info(doc_id: str):
    """Per-page size, rotation, blank flag and printed number."""
    _doc(doc_id)

    def run():
        doc = T.open_pdf(_file(doc_id))
        rows = [{"n": i + 1, "w": round(p.rect.width), "h": round(p.rect.height), "rotation": p.rotation, "blank": T.is_blank(p),
                 "number": T.printed_number(p)} for i, p in enumerate(doc)]
        doc.close()
        return rows
    return await run_in_threadpool(_guard, run)


@router.post("/tools/merge")
async def merge(body: MergeBody):
    """Merge several PDFs into one."""
    if len(body.doc_ids) < 2:
        raise HTTPException(400, "Select at least two documents to merge")
    docs = [_doc(i) for i in body.doc_ids]
    first = docs[0]

    def run():
        srcs = [(_file(d["id"]), body.passwords.get(d["id"])) for d in docs]
        specs = [body.page_specs.get(d["id"]) for d in docs]
        return T.merge(srcs, page_specs=specs if any(specs) else None)
    data = await run_in_threadpool(_guard, run)
    note = f"merged {len(docs)} documents"
    if body.mode == "download":
        return _pdf_response(data, _clean_name(body.name, "merged.pdf"))
    if body.mode == "save":
        _overwrite(first, data, note + " into this one")
        return {"id": first["id"], "mode": "save"}
    name = _clean_name(body.name, os.path.splitext(first["filename"])[0] + " (merged).pdf")
    new_id, name = _new_doc(data, first["ws"], first["folder"], name, first.get("ocr_lang") or "eng", f"— {note}: " + ", ".join(d["filename"] for d in docs),
                            stored=all(d.get("engine") == "tinker" for d in docs))
    return {"id": new_id, "filename": name, "mode": "save_as"}


@router.post("/tools/split")
async def split(body: SplitBody):
    """Split a PDF into several files."""
    d = _doc(body.doc_id)

    def run():
        doc = T.open_pdf(_file(d["id"]), body.password)
        parts = T.split(doc, ranges=body.ranges, every=body.every)
        doc.close()
        return parts
    parts = await run_in_threadpool(_guard, run)
    stem, made = os.path.splitext(d["filename"])[0], []
    for i, p in enumerate(parts, 1):
        nid, name = _new_doc(p, d["ws"], d["folder"], f"{stem} (part {i}).pdf", d.get("ocr_lang") or "eng", f"— split from {d['filename']}",
                             stored=d.get("engine") == "tinker")
        made.append({"id": nid, "filename": name})
    return {"created": made}


@router.post("/docs/{doc_id}/unlock")
async def unlock(doc_id: str, body: PwBody):
    """Remove the password from a locked PDF."""
    d = _doc(doc_id)
    if d["status"] == "parsing":
        raise HTTPException(409, "This document is being parsed right now")
    data, was = await run_in_threadpool(_guard, T.unlock, _file(doc_id), body.password or None)
    _overwrite(d, data, "removed password" if was["had_password"] else "removed restrictions")
    return {"ok": True, **was}


@router.get("/docs/{doc_id}/versions")
def versions(doc_id: str):
    """Saved versions of a document, newest first."""
    _doc(doc_id)
    return db.q("SELECT id, ts, note, size FROM versions WHERE doc=? ORDER BY ts DESC", (doc_id,))


@router.post("/docs/{doc_id}/revert")
def revert(doc_id: str, body: RevertBody):
    """Restore a previous version of a document."""
    d = _doc(doc_id)
    v = db.q("SELECT * FROM versions WHERE id=? AND doc=?", (body.version, doc_id))
    if not v or not os.path.exists(v[0]["path"]):
        raise HTTPException(404, "version not found")
    with open(v[0]["path"], "rb") as f:
        data = f.read()
    _overwrite(d, data, f"restored version from {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(v[0]['ts']))}")
    return {"ok": True}


# ----------------------------------------------------------------------------- Tinkerer: upload without parsing, file facts
TINKER_WS = "Tinkerer"
