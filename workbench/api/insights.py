"""Search, dashboard, XBRL cross-check and second-opinion endpoints."""
import os

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from workbench.core import db
from workbench.api import finance as finance_api
from workbench.core import search
from workbench.finance import second_opinion
from workbench.finance import xbrl

router = APIRouter(prefix="/api")


@router.get("/search")
async def do_search(q: str = "", statement: str = "", entity: str = "", limit: int = 40):
    """Lines (label, second-language label, concept, path), tables and documents matching the text; figures included."""
    return await run_in_threadpool(search.search, q, statement, entity, min(limit, 200))


@router.get("/dashboard")
async def dashboard():
    """Overview counts and quality metrics for the dashboard."""
    return await run_in_threadpool(search.stats)


@router.post("/search/reindex")
async def reindex():
    """Rebuild the full-text search index from all parsed documents."""
    n = await run_in_threadpool(search.reindex_all, lambda i: finance_api.structured(i))
    return {"indexed": n}


def _ticker_cik(doc_id):
    from workbench import ingest
    doc = finance_api.structured(doc_id, check=False)
    ids = (doc["document"].get("entity") or {}).get("identifiers") or {}
    key = ids.get("ticker") or doc["document"]["entity"]["key"]
    try:
        hit = ingest.resolve(key) or ingest.resolve(doc["document"]["entity"].get("name") or key)
    except ingest.NeedContact as e:
        raise HTTPException(409, str(e))
    if not hit:
        raise HTTPException(404, f"'{key}' is not a company known to the SEC; XBRL cross-checks only exist for US filers")
    return doc, hit


@router.get("/docs/{doc_id}/xbrl-check")
async def xbrl_check(doc_id: str, refresh: bool = False):
    """Compare statement lines with the values the company tagged in XBRL (SEC companyfacts) for the same period end."""
    def work():
        doc, hit = _ticker_cik(doc_id)
        facts = xbrl.fetch_facts(hit["cik"], refresh)
        out = xbrl.check(doc, facts)
        out["company"] = hit
        return out
    return await run_in_threadpool(work)


class Pages(BaseModel):
    """Request body: optional list of page numbers."""
    pages: list[int] | None = None


@router.post("/docs/{doc_id}/second-opinion")
async def start_second_opinion(doc_id: str, body: Pages | None = None):
    """Run Docling on the pages whose tables fail validation (or on the pages given) and compare the figures."""
    doc = await run_in_threadpool(finance_api.structured, doc_id)
    pages = (body.pages if body and body.pages else None) or second_opinion.weak_pages(doc)
    if not pages:
        return {"state": "none", "message": "Every table passes validation — nothing to double-check."}
    return second_opinion.run(doc_id, pages, doc)


@router.get("/docs/{doc_id}/second-opinion")
def get_second_opinion(doc_id: str):
    """Status of the second-opinion (alternative table engine) run for a document."""
    return second_opinion.status(doc_id)
