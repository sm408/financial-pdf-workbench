"""Queue state and log endpoints: filtered log listing, log statistics and clearing old entries."""

import time

from fastapi import HTTPException, Query
from pydantic import BaseModel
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


_ROW_BYTES = "LENGTH(msg) + LENGTH(level) + LENGTH(COALESCE(stage, '')) + 48"   # message + fixed per-row overhead (estimate of on-disk size)


def _log_filter(kind, ws, level, stage, doc, q, days, page=None):
    """WHERE clause + args shared by the log listing and statistics."""
    where, args = ["kind=?"], [kind]
    if ws is not None:
        where.append("(ws=? OR ws IS NULL)")
        args.append(ws)
    for col, val in (("level", level), ("stage", stage), ("doc", doc), ("page", page)):
        if val not in (None, ""):
            where.append(f"{col}=?")
            args.append(val)
    if q:
        where.append("msg LIKE ? ESCAPE '!'")
        args.append("%" + q.replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%")
    if days:
        where.append("ts>=?")
        args.append(time.time() - days * 86400)
    return " AND ".join(where), args


@app.get("/api/logs")
def logs(kind: str = Query("log"), ws: int | None = None, after: int = 0, limit: int = 300, level: str = "", stage: str = "",
         doc: str = "", q: str = "", days: float = 0, page: int | None = None):
    """Log entries after a given id. Filters: level, stage (processing/ocr/text/image/table/parsed), document, page,
    text search `q`, and `days` (only the last N days; 0 = all). Returns the newest `limit` matches, oldest first."""
    where, args = _log_filter(kind, ws, level, stage, doc, q, days, page)
    rows = db.q(f"SELECT * FROM logs WHERE {where} AND id>? ORDER BY id DESC LIMIT ?", (*args, after, max(1, min(limit, 5000))))
    return list(reversed(rows))


@app.get("/api/logs/stats")
def log_stats(kind: str = Query("log"), ws: int | None = None, level: str = "", stage: str = "", doc: str = "", q: str = "", days: float = 0):
    """How many log entries match, their estimated size, the time span, and a per-level / per-stage breakdown."""
    where, args = _log_filter(kind, ws, level, stage, doc, q, days)
    tot = db.q(f"SELECT COUNT(*) AS n, COALESCE(SUM({_ROW_BYTES}), 0) AS bytes, MIN(ts) AS oldest, MAX(ts) AS newest FROM logs WHERE {where}", args)[0]
    by = lambda col: {r["k"] or "": r["n"] for r in db.q(f"SELECT {col} AS k, COUNT(*) AS n FROM logs WHERE {where} GROUP BY {col}", args)}
    all_ = db.q(f"SELECT COUNT(*) AS n, COALESCE(SUM({_ROW_BYTES}), 0) AS bytes FROM logs WHERE kind=?", (kind,))[0]
    return {**tot, "by_level": by("level"), "by_stage": by("stage"), "all_count": all_["n"], "all_bytes": all_["bytes"]}


class ClearBody(BaseModel):
    """What to delete: entries older than N days and/or the oldest entries beyond a size budget."""
    older_than_days: float | None = None
    keep_mb: float | None = None
    include_history: bool = False       # also clear the History tab's events (default: only the technical log)


@app.post("/api/logs/clear")
def clear_logs(body: ClearBody):
    """Delete old log entries. `older_than_days` removes entries older than that (0 = everything); `keep_mb` keeps only the
    newest entries that fit in that many MB. Both may be given. Returns how many were deleted and what remains."""
    if body.older_than_days is None and body.keep_mb is None:
        raise HTTPException(400, "Give older_than_days and/or keep_mb")
    if (body.older_than_days or 0) < 0 or (body.keep_mb or 0) < 0:
        raise HTTPException(400, "Values must be zero or positive")
    kinds = ["log", "event"] if body.include_history else ["log"]
    mark = ",".join("?" * len(kinds))
    deleted = 0
    if body.older_than_days is not None:
        with db._lock:
            cur = db._conn.execute(f"DELETE FROM logs WHERE kind IN ({mark}) AND ts<?", (*kinds, time.time() - body.older_than_days * 86400 if body.older_than_days else time.time() + 1))
            db._conn.commit()
            deleted += cur.rowcount
    if body.keep_mb is not None:
        budget, used, cut = body.keep_mb * 1024 * 1024, 0, None
        for r in db.q(f"SELECT id, {_ROW_BYTES} AS b FROM logs WHERE kind IN ({mark}) ORDER BY id DESC", kinds):   # newest first: keep until the budget is spent
            used += r["b"]
            if used > budget:
                cut = r["id"]
                break
        if cut is not None:
            with db._lock:
                cur = db._conn.execute(f"DELETE FROM logs WHERE kind IN ({mark}) AND id<=?", (*kinds, cut))
                db._conn.commit()
                deleted += cur.rowcount
    if deleted:
        with db._lock:
            db._conn.execute("VACUUM")   # give the disk space back
    left = db.q(f"SELECT COUNT(*) AS n, COALESCE(SUM({_ROW_BYTES}), 0) AS bytes FROM logs WHERE kind IN ({mark})", kinds)[0]
    return {"deleted": deleted, "remaining": left["n"], "remaining_bytes": left["bytes"]}
