"""Background sync: run a ticker's catalog download and queue parsing."""

import json
import re
import threading
import time
from workbench.core import db

from .settings import NeedContact
from .sec import edgar_catalog, resolve
from .catalog import ir_catalog
from .library import download_one, upsert


# ----------------------------------------------------------------------------------------------- sync jobs
def run_sync(job_id, p):
    """discover -> catalog -> download missing, reporting progress in the ingest_jobs row."""
    def upd(**kw):
        sets = ", ".join(f"{k}=?" for k in kw)
        db.ex(f"UPDATE ingest_jobs SET {sets} WHERE id=?", (*kw.values(), job_id))
    try:
        ticker, kinds, years = p["ticker"].upper(), p.get("kinds") or None, int(p.get("years", 5))
        entity = ticker
        items = []
        if "sec" in p.get("sources", ["sec"]):
            upd(step="resolving ticker")
            info = resolve(p["ticker"])
            if info:
                entity = info["ticker"]
                db.ex("INSERT OR REPLACE INTO entity_alias(alias, entity) VALUES(?,?)", (re.sub(r"[^a-z0-9]+", " ", re.sub(r"\b(inc|corp|ltd|co|plc|the)\b\.?", "", info["name"].lower())).strip(), entity))
                upd(step=f"listing SEC filings for {info['name']}")
                items += edgar_catalog(entity, info["cik"], years, kinds)
            elif "ir" not in p.get("sources", []):
                raise RuntimeError(f"'{p['ticker']}' was not found in SEC's company list (non-US companies: add their investor-relations site or PDF links).")
        if p.get("site") and "ir" in p.get("sources", ["ir"]):
            upd(step=f"crawling {p['site']}")
            items += ir_catalog(entity, p["site"], years, kinds)
        for it in items:
            it["entity"] = entity
        upd(found=upsert(items) + 0, step="catalog updated")
        db.log(f"Pipeline {entity}: {len(items)} report(s) found", "info", "event")
        if p.get("download", True):
            todo = db.q("SELECT id FROM catalog WHERE entity=? AND status IN ('found','failed') ORDER BY COALESCE(fiscal_year,0) DESC, COALESCE(filed,'') DESC", (entity,))
            if kinds:
                todo = [t for t in todo if db.q("SELECT 1 FROM catalog WHERE id=? AND kind IN (%s)" % ",".join("?" * len(kinds)), (t["id"], *kinds))]
            todo = todo[: int(p.get("max_items", 12))]
            ok = bad = 0
            for n, t in enumerate(todo, 1):
                upd(step=f"downloading {n}/{len(todo)}", downloaded=ok, failed=bad)
                ok, bad = (ok + 1, bad) if download_one(t["id"]) else (ok, bad + 1)
            upd(downloaded=ok, failed=bad)
        upd(status="done", step="finished", finished=time.time())
    except NeedContact as e:
        upd(status="needs-contact", step=str(e), finished=time.time(), error=str(e))
    except Exception as e:
        upd(status="failed", step="failed", error=str(e)[:400], finished=time.time())
        db.log(f"Pipeline {p.get('ticker')}: {e}", "error", "event")


def submit(params):
    """Record an ingest job and start it in the background; returns the job id."""
    jid = db.ex("INSERT INTO ingest_jobs(ticker,status,step,params,started) VALUES(?,?,?,?,?)", (params["ticker"].upper(), "running", "starting", json.dumps(params), time.time()))
    threading.Thread(target=run_sync, args=(jid, params), daemon=True, name=f"ingest-{jid}").start()
    return jid
