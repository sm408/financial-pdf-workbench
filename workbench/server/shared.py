"""Request models and lookup helpers shared by the server routes."""

import re
from fastapi import HTTPException
from pydantic import BaseModel
from workbench.core import db


class Name(BaseModel):
    """Request body carrying a name."""
    name: str


def _doc(doc_id):
    rows = db.q("SELECT * FROM documents WHERE id=?", (doc_id,)) if re.fullmatch(r"[0-9a-f]{32}", doc_id) else []
    if not rows:
        raise HTTPException(404, "document not found")
    return rows[0]


def _clean_name(name):
    name = re.sub(r"\s+", " ", name or "").strip()
    if not name or len(name) > 60:
        raise HTTPException(400, "Workspace name must be 1-60 characters")
    return name
