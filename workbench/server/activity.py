"""Queue state and log endpoints."""

from fastapi import Query
from workbench.core import db
from workbench.core import jobs

from .core import app


# ---- queue / history / logs ------------------------------------------------------------------
@app.get("/api/queue")
def queue_state():
    """Parse queue with live per-page progress."""
    rows = _queue_rows()
    for r in rows:
        if r["status"] == "parsing" and r["id"] in jobs.PROGRESS:
            r["progress"] = jobs.PROGRESS[r["id"]]
    return rows


def _queue_rows():
    return db.q("""SELECT d.*, w.name AS ws_name FROM documents d JOIN workspaces w ON w.id = d.ws
                   WHERE d.status IN ('queued','parsing','failed','cancelled','locked')
                   ORDER BY CASE d.status WHEN 'parsing' THEN 0 WHEN 'queued' THEN 1 WHEN 'locked' THEN 2 ELSE 3 END, d.created""")


@app.get("/api/logs")
def logs(kind: str = Query("log"), ws: int | None = None, after: int = 0, limit: int = 300, level: str = ""):
    """Activity log entries after a given id, filtered by kind, workspace and level."""
    sql, args = "SELECT * FROM logs WHERE kind=? AND id>?", [kind, after]
    if ws is not None:
        sql += " AND (ws=? OR ws IS NULL)"
        args.append(ws)
    if level:
        sql += " AND level=?"
        args.append(level)
    rows = db.q(sql + " ORDER BY id DESC LIMIT ?", (*args, min(limit, 1000)))
    return list(reversed(rows))
