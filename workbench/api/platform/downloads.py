"""Bulk export endpoints: one document, one company, or everything, as JSON bundles and zip archives."""

import json
from fastapi import HTTPException
from fastapi.concurrency import run_in_threadpool
import io
import zipfile
from fastapi import Query
from fastapi.responses import Response

from .helpers import router, slug
from .library import _company_ids
from .company import company_record
from .text_blocks import text_blocks
from .metrics import metric_items
from .routes import KINDS


def full_document(company_id, kind, granularity=None, metric_ids=None):
    """The complete response of one format, as one document (nothing paged away)."""
    if kind == "company":
        return [company_record(company_id)]
    if kind == "text-blocks":
        rows = text_blocks(company_id)
        return {"pageSize": len(rows), "count": len(rows), "pageNum": 0, "totalToSkip": None, "data": rows}
    items = metric_items(company_id, granularity, metric_ids)
    return {"pageIndex": 0, "pageSize": len(items), "totalCount": len(items), "totalPages": 1, "items": items}


def _dump(obj):
    return json.dumps(obj, indent=2, ensure_ascii=False)


def _attach(body, name, media):
    return Response(body, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})


def _zip(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, obj in files.items():
            z.writestr(name, _dump(obj))
    return buf.getvalue()


def _company_files(cid, prefix="", granularity=None):
    return {f"{prefix}{k}.json": full_document(cid, k, granularity) for k in KINDS}


@router.get("/export.zip")
async def export_everything(granularity: str | None = Query(None)):
    """Every company, three files each, in one zip (folder per company)."""
    def build():
        files = {}
        for cid in _company_ids():
            files.update(_company_files(cid, f"{cid}/", granularity))
        return files
    files = await run_in_threadpool(build)
    if not files:
        raise HTTPException(404, "no parsed documents to export")
    return _attach(await run_in_threadpool(_zip, files), "all-companies-api-format.zip", "application/zip")


@router.get("/export/{company_id}.zip")
async def export_company_zip(company_id: str, granularity: str | None = Query(None)):
    """Download one company's export files as a zip."""
    files = await run_in_threadpool(_company_files, company_id, "", granularity)
    return _attach(await run_in_threadpool(_zip, files), f"{slug(company_id)}-api-format.zip", "application/zip")


@router.get("/export/{company_id}/{kind}.json")
async def export_one(company_id: str, kind: str, granularity: str | None = Query(None), metricIds: str | None = Query(None)):
    """Download a single export format for a company."""
    if kind not in KINDS:
        raise HTTPException(404, f"unknown format {kind!r}: use company, text-blocks or metrics")
    ids = [m.strip() for m in metricIds.split(",") if m.strip()] if metricIds else None
    doc = await run_in_threadpool(full_document, company_id, kind, granularity, ids)
    return _attach(_dump(doc), f"{slug(company_id)}-{kind}.json", "application/json")
