"""Shared helpers for the Tinkerer API: document/file lookup, safe naming, backups, and the router."""

import os
import posixpath
import re
import shutil
import time
import uuid
from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from workbench.core import db
from workbench.core import jobs
from workbench.parsing import pdf_tools as T
from workbench.parsing.pdf_parser import PDF_LOCK


router = APIRouter(prefix="/api")
VERSIONS = os.path.join(db.DATA, "versions")
os.makedirs(VERSIONS, exist_ok=True)
KEEP_VERSIONS = 20


# ----------------------------------------------------------------------------- helpers
def _doc(doc_id):
    rows = db.q("SELECT * FROM documents WHERE id=?", (doc_id,)) if re.fullmatch(r"[0-9a-f]{32}", doc_id or "") else []
    if not rows:
        raise HTTPException(404, "document not found")
    return rows[0]


def _file(doc_id):
    return os.path.join(db.FILES, doc_id + ".pdf")


def _label(d):
    return posixpath.join(d["folder"], d["filename"]) if d["folder"] else d["filename"]


def _guard(fn, *a, **kw):
    """Run a pdftools call under the PyMuPDF lock and map its errors to HTTP status codes."""
    try:
        with PDF_LOCK:
            return fn(*a, **kw)
    except T.PasswordRequired:
        raise HTTPException(423, "This PDF is password protected — unlock it first")
    except T.WrongPassword:
        raise HTTPException(403, "Wrong password")
    except T.PdfToolsError as e:
        raise HTTPException(400, str(e))


def _unique_name(ws, folder, name):
    taken = {r["filename"].lower() for r in db.q("SELECT filename FROM documents WHERE ws=? AND folder=?", (ws, folder))}
    stem, ext = os.path.splitext(name)
    out, k = name, 2
    while out.lower() in taken:
        out, k = f"{stem} ({k}){ext}", k + 1
    return out


def _clean_name(name, fallback):
    name = re.sub(r'[\\/:*?"<>|]+', "_", (name or "").strip()) or fallback
    return name if name.lower().endswith(".pdf") else name + ".pdf"


def _purge(doc_id):
    try:
        os.remove(os.path.join(db.RESULTS, doc_id + ".json"))
    except OSError:
        pass
    for f in os.listdir(db.CACHE):
        if f.startswith(doc_id):
            try:
                os.remove(os.path.join(db.CACHE, f))
            except OSError:
                pass


def _new_doc(data, ws, folder, name, ocr_lang="eng", note="", stored=False):
    """stored=True: keep the PDF but don't parse it (Tinkerer documents are parsed only on request)."""
    doc_id = uuid.uuid4().hex
    with open(_file(doc_id), "wb") as f:
        f.write(data)
    name = _unique_name(ws, folder, name)
    status = "queued"
    if stored:
        status = "locked" if T.info(data).get("needs_password") else "stored"
    db.ex("""INSERT INTO documents(id,ws,folder,filename,size,status,engine,created,ocr_lang)
             VALUES(?,?,?,?,?,?,?,?,?)""", (doc_id, ws, folder, name, len(data), status, "tinker" if stored else "fast", time.time(), ocr_lang))
    db.log(f"Created {posixpath.join(folder, name)} {note}".strip(), "info", "event", doc_id, ws)
    if not stored:
        jobs.enqueue(doc_id)
    return doc_id, name


def _backup(doc_id, note):
    src = _file(doc_id)
    if not os.path.exists(src):
        return None
    d = os.path.join(VERSIONS, doc_id)
    os.makedirs(d, exist_ok=True)
    ts = time.time()
    dst = os.path.join(d, f"{int(ts * 1000)}.pdf")
    shutil.copyfile(src, dst)
    vid = db.ex("INSERT INTO versions(doc,ts,note,size,path) VALUES(?,?,?,?,?)", (doc_id, ts, note, os.path.getsize(dst), dst))
    for old in db.q("SELECT id,path FROM versions WHERE doc=? ORDER BY ts DESC LIMIT -1 OFFSET ?", (doc_id, KEEP_VERSIONS)):
        try:
            os.remove(old["path"])
        except OSError:
            pass
        db.ex("DELETE FROM versions WHERE id=?", (old["id"],))
    return vid


def _overwrite(d, data, note):
    """Replace a document's PDF (keeping the previous one as a restorable version) and re-parse it."""
    if d["status"] == "parsing":
        raise HTTPException(409, "This document is being parsed right now — cancel it or wait, then save")
    _backup(d["id"], note)
    with open(_file(d["id"]), "wb") as f:
        f.write(data)
    _purge(d["id"])
    stored = d.get("engine") == "tinker"   # Tinkerer documents are only parsed when asked
    db.ex("UPDATE documents SET size=?, status=?, error=NULL, pages=0, done_pages=0, tables=0, images=0, texts=0, created=?, finished=NULL WHERE id=?",
          (len(data), "stored" if stored else "queued", time.time(), d["id"]))
    db.log(f"Saved changes to {_label(d)} — {note}", "info", "event", d["id"], d["ws"])
    if not stored:
        jobs.enqueue(d["id"])


def _pdf_response(data, name):
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}"'})
