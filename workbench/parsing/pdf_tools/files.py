"""File-level PDF operations: open, save, info, metadata, merge, append, split."""

import pymupdf

from .errors import PasswordRequired, PdfToolsError, WrongPassword
from .pagespec import parse_pages
from .page_ops import assemble, delete_pages, duplicate_pages, insert_blank, keep_pages, reorder, reverse, rotate_pages
from .ordering import sort_pages
from .cleanup import auto_rotate, crop_margins, deskew, normalize, remove_blank


# ----------------------------------------------------------------------------- open / save
def open_pdf(src, password=None):
    """Open a path, bytes or an open Document. Raises PasswordRequired / WrongPassword for locked files."""
    if isinstance(src, pymupdf.Document):
        return src
    try:
        doc = pymupdf.open(stream=bytes(src), filetype="pdf") if isinstance(src, (bytes, bytearray)) else pymupdf.open(src)
    except Exception as e:
        raise PdfToolsError(f"not a readable PDF: {e}")
    if doc.needs_pass:
        if not password:
            doc.close()
            raise PasswordRequired("this PDF needs a password")
        if not doc.authenticate(password):
            doc.close()
            raise WrongPassword("wrong password")
    return doc


def save_bytes(doc, optimize=True, protect=None):
    """Serialise without any encryption (unless protect={'user_pw':..,'owner_pw':..}) — this is what strips a password."""
    kw = dict(garbage=3, deflate=True) if optimize else {}
    if protect:
        return doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=protect.get("user_pw", ""),
                           owner_pw=protect.get("owner_pw") or protect.get("user_pw", ""), **kw)
    return doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_NONE, **kw)


def _is_encrypted(doc):
    return bool(doc.is_encrypted or (doc.metadata or {}).get("encryption"))  # is_encrypted flips to False once authenticated


def _is_restricted(doc):
    need = pymupdf.PDF_PERM_MODIFY | pymupdf.PDF_PERM_COPY | pymupdf.PDF_PERM_ANNOTATE | pymupdf.PDF_PERM_ASSEMBLE
    return _is_encrypted(doc) and (doc.permissions & need) != need


def info(src, password=None):
    """Light facts about a file without raising on locked PDFs."""
    try:
        doc = pymupdf.open(stream=bytes(src), filetype="pdf") if isinstance(src, (bytes, bytearray)) else pymupdf.open(src)
    except Exception as e:
        return {"readable": False, "error": str(e)}
    locked = doc.needs_pass
    if locked and password and doc.authenticate(password):
        locked = False
    out = {"readable": True, "pages": doc.page_count if not locked else None, "encrypted": _is_encrypted(doc), "needs_password": bool(locked),
           "restricted": bool(not locked and _is_restricted(doc))}
    if not locked and doc.page_count:
        out["first_page_size"] = [round(doc[0].rect.width), round(doc[0].rect.height)]
    doc.close()
    return out


def set_metadata(doc, values):
    """Set title, author, subject, keywords, creator or producer."""
    allowed = {"title", "author", "subject", "keywords", "creator", "producer"}
    meta = dict(doc.metadata or {})
    meta.update({k: v for k, v in values.items() if k in allowed})
    doc.set_metadata(meta)
    return "metadata updated"


# ----------------------------------------------------------------------------- multi-document
def merge(sources, page_specs=None):
    """sources: [path | bytes | Document | (src, password)] in order. page_specs: optional per-source page spec. -> bytes"""
    out = pymupdf.open()
    for k, s in enumerate(sources):
        src, pw = s if isinstance(s, tuple) else (s, None)
        d = open_pdf(src, pw)
        idx = parse_pages(page_specs[k], d.page_count) if page_specs and page_specs[k] else list(range(d.page_count))
        for i in idx:
            out.insert_pdf(d, from_page=i, to_page=i)
        if not isinstance(src, pymupdf.Document):
            d.close()
    if not out.page_count:
        raise PdfToolsError("nothing to merge")
    data = save_bytes(out)
    out.close()
    return data


def append(doc, others):
    """Append other documents to `doc` in place."""
    for s in others:
        src, pw = s if isinstance(s, tuple) else (s, None)
        d = open_pdf(src, pw)
        doc.insert_pdf(d)
        d.close()
    return f"appended {len(others)} document(s)"


def split(doc, ranges=None, every=None):
    """ranges: '1-3,4-6' (each comma part = one file) | every: N pages per file. -> [bytes]"""
    n = doc.page_count
    groups = [list(range(i, min(i + int(every), n))) for i in range(0, n, int(every))] if every else \
        [parse_pages(p, n) for p in str(ranges).split(",") if p.strip()]
    if not groups:
        raise PdfToolsError("give ranges or every")
    outs = []
    for g in groups:
        d = pymupdf.open()
        for i in g:
            d.insert_pdf(doc, from_page=i, to_page=i)
        outs.append(save_bytes(d))
        d.close()
    return outs


def unlock(src, password=None):
    """Return the PDF with its password and permission restrictions removed. You must supply the password for a
    user-password-protected file; files that only restrict printing/copying open with an empty password."""
    doc = open_pdf(src, password)
    was = {"had_password": bool(password) and _is_encrypted(doc), "encrypted": _is_encrypted(doc), "restricted": _is_restricted(doc)}
    data = save_bytes(doc)
    doc.close()
    return data, was


def protect(src, user_pw, owner_pw=None, password=None):
    """Return the PDF bytes protected with a user (and optional owner) password."""
    doc = open_pdf(src, password)
    data = save_bytes(doc, protect={"user_pw": user_pw, "owner_pw": owner_pw})
    doc.close()
    return data


# ----------------------------------------------------------------------------- op dispatcher
OPS = {
    "delete": lambda d, o: delete_pages(d, o["pages"]),
    "keep": lambda d, o: keep_pages(d, o["pages"]),
    "reorder": lambda d, o: reorder(d, o["order"]),
    "reverse": lambda d, o: reverse(d),
    "rotate": lambda d, o: rotate_pages(d, o.get("pages", "all"), o.get("angle", 90)),
    "insert_blank": lambda d, o: insert_blank(d, o.get("after"), o.get("count", 1), o.get("size")),
    "duplicate": lambda d, o: duplicate_pages(d, o["pages"]),
    "assemble": lambda d, o: assemble(d, o["pages"]),
    "sort": lambda d, o: sort_pages(d, o.get("by", "number"), o.get("reverse", False)),
    "normalize": lambda d, o: normalize(d, o.get("size", "A4"), o.get("orient", "auto"), o.get("fit", "contain"), o.get("margin", 0), o.get("pages", "all")),
    "auto_rotate": lambda d, o: auto_rotate(d, o.get("pages", "all")),
    "deskew": lambda d, o: deskew(d, o.get("pages", "all")),
    "crop": lambda d, o: crop_margins(d, o.get("pages", "all"), o.get("margins"), o.get("auto", False)),
    "remove_blank": lambda d, o: remove_blank(d),
    "metadata": lambda d, o: set_metadata(d, o.get("values", {})),
}
