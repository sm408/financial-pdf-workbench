"""Pydantic request bodies for the Tinkerer endpoints."""

from pydantic import BaseModel


# ----------------------------------------------------------------------------- models
class EditBody(BaseModel):
    """Request body: page operations and how to save the result."""
    ops: list[dict]
    mode: str = "save_as"          # save (overwrite) | save_as | download
    name: str | None = None
    ws: int | None = None
    password: str | None = None
    protect: str | None = None      # give the result this password


class MergeBody(BaseModel):
    """Request body: documents to merge and how to save."""
    doc_ids: list[str]
    name: str | None = None
    mode: str = "save_as"          # save_as | save (merge into the first document) | download
    passwords: dict[str, str] = {}
    page_specs: dict[str, str] = {}


class SplitBody(BaseModel):
    """Request body: split by page ranges or every N pages."""
    doc_id: str
    ranges: str | None = None
    every: int | None = None
    password: str | None = None


class PwBody(BaseModel):
    """Request body: a PDF password."""
    password: str = ""


class RevertBody(BaseModel):
    """Request body: version id to restore."""
    version: int
