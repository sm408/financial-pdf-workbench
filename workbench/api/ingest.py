"""Pipeline endpoints: settings, ticker resolution, sync jobs, catalog, coverage, manual links."""
import json
import re
import threading
import time

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from workbench.core import db
from workbench import ingest

router = APIRouter(prefix="/api")


class Settings(BaseModel):
    """Request body for ingest settings."""
    sec_user_agent: str | None = None


@router.get("/settings")
def get_settings():
    """Current ingest settings and whether an SEC contact is configured."""
    ua = ingest.setting("sec_user_agent") or ""
    return {"sec_user_agent": ua, "sec_ready": bool(ingest.sec_ua())}


@router.put("/settings")
def put_settings(body: Settings):
    """Save ingest settings; the SEC User-Agent must contain a real e-mail address."""
    if body.sec_user_agent is not None:
        if body.sec_user_agent and not re.search(r"\S+@\S+\.\S+", body.sec_user_agent):
            raise HTTPException(400, "Include a name and a real e-mail address, e.g. 'Jane Doe jane@example.com' — SEC asks automated clients to identify themselves.")
        ingest.set_setting("sec_user_agent", body.sec_user_agent.strip())
    return get_settings()


@router.get("/pipeline/resolve")
async def resolve(q: str):
    """Resolve a ticker or company name to its SEC identity."""
    try:
        r = await run_in_threadpool(ingest.resolve, q)
    except ingest.NeedContact as e:
        raise HTTPException(428, str(e))
    if not r:
        raise HTTPException(404, "not found in SEC's company list")
    return r


class Sync(BaseModel):
    """Request body for a catalog sync: ticker, years, report kinds, sources."""
    ticker: str
    years: int = 5
    kinds: list[str] = ["annual", "interim", "earnings-release", "proxy"]
    sources: list[str] = ["sec"]
    site: str | None = None
    download: bool = True
    max_items: int = 12


@router.post("/pipeline/sync")
def sync(body: Sync):
    """Start a background sync of a ticker's reports (SEC requires a contact first)."""
    if "sec" in body.sources and not ingest.sec_ua():
        raise HTTPException(428, "SEC requires you to identify yourself. Enter your name and e-mail in Pipeline → Settings first.")
    return {"job": ingest.submit(body.model_dump())}


@router.get("/pipeline/jobs")
def jobs(limit: int = 15):
    """Recent ingest jobs, newest first."""
    return db.q("SELECT * FROM ingest_jobs ORDER BY id DESC LIMIT ?", (limit,))


@router.get("/pipeline/catalog")
def catalog(entity: str = ""):
    """Catalog entries (optionally one entity) joined with their parse status."""
    sql = """SELECT c.*, d.status AS doc_status, d.tables AS doc_tables, d.pages AS doc_pages FROM catalog c LEFT JOIN documents d ON d.id = c.doc_id"""
    rows = db.q(sql + (" WHERE c.entity=?" if entity else "") + " ORDER BY COALESCE(c.fiscal_year,0) DESC, COALESCE(c.filed,'') DESC", (entity.upper(),) if entity else ())
    for r in rows:
        r["state"] = r["doc_status"] if r["doc_status"] and r["status"] == "downloaded" else r["status"]
        if r["state"] == "done":
            r["state"] = "parsed"
    return rows


@router.get("/pipeline/coverage")
def coverage(entity: str):
    """Coverage grid of report kinds by fiscal year for an entity."""
    rows = catalog(entity)
    kinds = ["annual", "interim", "earnings-release", "proxy", "presentation", "sustainability", "other"]
    years = sorted({r["fiscal_year"] for r in rows if r["fiscal_year"]}, reverse=True)
    cells = {}
    rank = {"parsed": 4, "queued": 3, "parsing": 3, "downloaded": 3, "downloading": 2, "found": 1, "failed": 0}
    for r in rows:
        if not r["fiscal_year"]:
            continue
        c = cells.setdefault(f"{r['fiscal_year']}|{r['kind']}", {"count": 0, "state": r["state"]})
        c["count"] += 1
        if rank.get(r["state"], 0) > rank.get(c["state"], 0):
            c["state"] = r["state"]
    return {"entity": entity.upper(), "years": years, "kinds": [k for k in kinds if any(r["kind"] == k for r in rows)] or kinds[:4], "cells": cells}


@router.post("/pipeline/catalog/{cid}/download")
def download(cid: int):
    """Download one catalog item in the background and add it to the library."""
    if not db.q("SELECT 1 FROM catalog WHERE id=?", (cid,)):
        raise HTTPException(404, "not in catalog")
    threading.Thread(target=ingest.download_one, args=(cid,), daemon=True).start()
    return {"ok": True}


@router.delete("/pipeline/catalog/{cid}")
def remove(cid: int):
    """Remove an item from the catalog."""
    db.ex("DELETE FROM catalog WHERE id=?", (cid,))
    return {"ok": True}


class Link(BaseModel):
    """Request body for adding a report by URL."""
    entity: str
    url: str
    kind: str | None = None
    fiscal_year: int | None = None
    title: str | None = None


@router.post("/pipeline/add-url")
def add_url(body: Link):
    """Add a report to the catalog by URL, classifying its kind if not given."""
    if not re.match(r"https?://", body.url):
        raise HTTPException(400, "a full http(s) URL is required")
    kind = body.kind or ingest.classify(body.title or "", body.url)
    m = re.search(r"(20\d{2}|19\d{2})", (body.title or "") + body.url)
    new = ingest.upsert([{"entity": body.entity.upper(), "kind": kind, "fiscal_year": body.fiscal_year or (int(m.group(1)) if m else None), "period_end": None, "filed": None,
                          "title": body.title or body.url.rsplit("/", 1)[-1], "url": body.url, "source": "url", "form": None}])
    return {"added": new}
