"""Page-level operations: delete, keep, reorder, reverse, rotate, insert, duplicate."""

import pymupdf

from .errors import PAPER, PdfToolsError
from .pagespec import parse_pages
from .ordering import _replace


# ----------------------------------------------------------------------------- page operations
def delete_pages(doc, pages):
    """Delete pages by spec (never all of them)."""
    idx = sorted(set(parse_pages(pages, doc.page_count)))
    if len(idx) >= doc.page_count:
        raise PdfToolsError("can't delete every page")
    doc.delete_pages(idx)
    return f"deleted {len(idx)} page(s)"


def keep_pages(doc, pages):
    """Keep only the given pages."""
    doc.select(parse_pages(pages, doc.page_count))
    return f"kept {doc.page_count} page(s)"


def reorder(doc, order):
    """order: new page sequence as 1-based page numbers, e.g. [3,1,2]. Pages left out are dropped; repeats duplicate."""
    idx = parse_pages(order, doc.page_count)
    if not idx:
        raise PdfToolsError("empty order")
    doc.select(idx)
    return "reordered pages"


def reverse(doc):
    """Reverse the page order."""
    doc.select(list(range(doc.page_count - 1, -1, -1)))
    return "reversed page order"


def rotate_pages(doc, pages, angle):
    """Rotate pages by a multiple of 90 degrees."""
    if angle % 90:
        raise PdfToolsError("angle must be a multiple of 90")
    idx = parse_pages(pages, doc.page_count)
    for i in idx:
        doc[i].set_rotation((doc[i].rotation + int(angle)) % 360)
    return f"rotated {len(idx)} page(s) by {angle}°"


def insert_blank(doc, after=None, count=1, size=None):
    """Insert blank page(s) after 1-based page `after` (0 = at start, None = at end)."""
    pos = doc.page_count if after is None else int(after)
    w, h = size or (tuple(doc[min(max(pos - 1, 0), doc.page_count - 1)].rect[2:]) if doc.page_count else PAPER["A4"])
    for k in range(int(count)):
        doc.new_page(pno=pos + k, width=w, height=h)
    return f"inserted {count} blank page(s)"


def duplicate_pages(doc, pages):
    """Duplicate pages, each copy placed after its original."""
    idx = parse_pages(pages, doc.page_count)
    for off, i in enumerate(idx):
        doc.fullcopy_page(i + off, i + off + 1)  # each copy lands right after its original
    return f"duplicated {len(idx)} page(s)"


def assemble(doc, items):
    """Rebuild the document from an explicit page list (what a page-organiser UI produces).

    items: [{"page": 3, "rotate": 90}, {"blank": True, "size": [595, 842]}, ...] — repeats duplicate a page, omissions delete it.
    """
    out = pymupdf.open()
    for it in items:
        if it.get("blank"):
            w, h = it.get("size") or (PAPER["A4"] if not out.page_count else tuple(out[-1].rect[2:]))
            out.new_page(width=w, height=h)
            continue
        p = int(it["page"]) - 1
        if not 0 <= p < doc.page_count:
            raise PdfToolsError(f"page {p + 1} is out of range")
        out.insert_pdf(doc, from_page=p, to_page=p)
        if it.get("rotate"):
            pg = out[-1]
            pg.set_rotation((pg.rotation + int(it["rotate"])) % 360)
    if not out.page_count:
        raise PdfToolsError("the result would have no pages")
    n = out.page_count
    _replace(doc, out)
    return f"assembled {n} page(s)"
