"""Read-only /api/v1 endpoints: companies, text blocks, metrics."""

import math
from fastapi import HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from .helpers import router
from .library import _company_ids, _need, _result
from .company import company_record
from .text_blocks import text_blocks
from .metrics import metric_items


# ----------------------------------------------------------------------------- API
class PageReq(BaseModel):
    """Paged request body for metric queries."""
    pageIndex: int = 1
    pageSize: int = 10000
    companyId: str
    granularity: str | None = None
    metricIds: list[str] | None = None
    toCurrency: str | None = None


class TextReq(BaseModel):
    """Paged request body for text-block queries."""
    pageNum: int = 0
    pageSize: int = 10000
    companyId: str


@router.get("/companies")
async def companies():
    """List all companies."""
    return await run_in_threadpool(lambda: [company_record(c) for c in _company_ids()])


@router.get("/companies/{company_id}")
async def company(company_id: str):
    """One company record."""
    return await run_in_threadpool(lambda: [company_record(company_id)])


@router.post("/text-blocks")
async def text_blocks_ep(body: TextReq):
    """Paged narrative text blocks for a company."""
    rows = await run_in_threadpool(text_blocks, body.companyId)
    n, start = max(1, body.pageSize), max(0, body.pageNum) * max(1, body.pageSize)
    page = rows[start:start + n]
    return {"pageSize": body.pageSize, "count": len(page), "pageNum": body.pageNum, "totalToSkip": None, "data": page}


@router.post("/metrics")
async def metrics_ep(body: PageReq):
    """Paged metrics for a company, optionally by year or quarter."""
    if body.granularity not in (None, "year", "quarter"):
        raise HTTPException(422, "granularity must be 'year' or 'quarter'")
    docs = _need(body.companyId)
    cur = next(((_result(d).get("meta") or {}).get("currencies", {}).get("reporting") for d in docs), None)
    if body.toCurrency and cur and body.toCurrency.upper() != cur.upper():
        raise HTTPException(422, f"currency conversion is not supported: the filings report in {cur}")
    items = await run_in_threadpool(metric_items, body.companyId, body.granularity, body.metricIds)
    size = max(1, body.pageSize)
    idx = max(0, body.pageIndex - 1)                             # request pages are 1-based, response pageIndex is 0-based
    return {"pageIndex": idx, "pageSize": body.pageSize, "totalCount": len(items), "totalPages": max(1, math.ceil(len(items) / size)),
            "items": items[idx * size:(idx + 1) * size]}

KINDS = {"company": "company", "text-blocks": "text-blocks", "metrics": "metrics"}
