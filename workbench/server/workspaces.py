"""Workspace endpoints: list, create, rename, delete (with document file cleanup)."""

import os
import time
from fastapi import HTTPException
from workbench.core import db
from workbench.core import jobs
from workbench.core import search

from .core import app
from .shared import Name, _clean_name


# ---- workspaces ------------------------------------------------------------------------------
@app.get("/api/workspaces")
def workspaces():
    """List workspaces with document counts."""
    return db.q("""SELECT w.id, w.name, w.created, COUNT(d.id) AS docs,
                   SUM(d.status IN ('queued','parsing')) AS active
                   FROM workspaces w LEFT JOIN documents d ON d.ws = w.id WHERE w.name <> 'Quick scan' GROUP BY w.id ORDER BY w.id""")


@app.post("/api/workspaces")
def create_workspace(body: Name):
    """Create a workspace (unique name, 1-60 characters)."""
    name = _clean_name(body.name)
    if db.q("SELECT 1 FROM workspaces WHERE name=?", (name,)):
        raise HTTPException(409, "A workspace with that name already exists")
    wid = db.ex("INSERT INTO workspaces(name,created) VALUES(?,?)", (name, time.time()))
    db.log(f"Workspace created: {name}", "info", "event", None, wid)
    return {"id": wid, "name": name}


@app.patch("/api/workspaces/{wid}")
def rename_workspace(wid: int, body: Name):
    """Rename a workspace."""
    name = _clean_name(body.name)
    if db.q("SELECT 1 FROM workspaces WHERE name=? AND id<>?", (name, wid)):
        raise HTTPException(409, "A workspace with that name already exists")
    db.ex("UPDATE workspaces SET name=? WHERE id=?", (name, wid))
    db.log(f"Workspace renamed to {name}", "info", "event", None, wid)
    return {"id": wid, "name": name}


def _remove_doc_files(doc_id):
    try:
        search.drop_doc(doc_id)
    except Exception:
        pass
    for folder, ext in ((db.FILES, ".pdf"), (db.RESULTS, ".json")):
        try:
            os.remove(os.path.join(folder, doc_id + ext))
        except OSError:
            pass
    for f in os.listdir(db.CACHE):
        if f.startswith(doc_id):
            try:
                os.remove(os.path.join(db.CACHE, f))
            except OSError:
                pass


@app.delete("/api/workspaces/{wid}")
def delete_workspace(wid: int):
    """Delete a workspace and its documents (never the last one)."""
    if len(db.q("SELECT id FROM workspaces")) < 2:
        raise HTTPException(400, "Can't delete the only workspace")
    w = db.q("SELECT name FROM workspaces WHERE id=?", (wid,))
    if not w:
        raise HTTPException(404, "workspace not found")
    for d in db.q("SELECT id FROM documents WHERE ws=?", (wid,)):
        jobs.cancel(d["id"])
        _remove_doc_files(d["id"])
    db.ex("DELETE FROM documents WHERE ws=?", (wid,))
    db.ex("DELETE FROM workspaces WHERE id=?", (wid,))
    db.log(f"Workspace deleted: {w[0]['name']}", "warn", "event")
    return {"ok": True}
