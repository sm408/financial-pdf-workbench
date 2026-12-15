"""Document-lookup helpers shared by the platform endpoints (resolve companies, load parsed results)."""

import json
import os
from fastapi import HTTPException
from workbench.core import db

from .helpers import slug


# ----------------------------------------------------------------------------- library access
def _docs(company_id):
    """Documents (newest fiscal year first) whose entity slug is company_id."""
    rows = db.q("SELECT * FROM documents WHERE status='done' AND entity IS NOT NULL")
    mine = [r for r in rows if slug(r["entity"]) == slug(company_id)]
    return sorted(mine, key=lambda r: (r["fiscal_year"] or 0, r["finished"] or 0), reverse=True)


def _result(doc):
    with open(os.path.join(db.RESULTS, doc["id"] + ".json"), encoding="utf-8") as f:
        r = json.load(f)
    r.setdefault("filename", doc["filename"])
    return r


def _company_ids():
    seen = {}
    for r in db.q("SELECT entity FROM documents WHERE status='done' AND entity IS NOT NULL"):
        seen.setdefault(slug(r["entity"]), r["entity"])
    return seen


def _need(company_id):
    docs = _docs(company_id) if company_id else []
    if not docs:
        raise HTTPException(404, f"no parsed documents for company {company_id!r}")
    return docs
