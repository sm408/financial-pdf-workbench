"""Page ordering by printed page number; blank-page detection."""

import re

from .errors import PdfToolsError


def _replace(doc, new):
    """Make `doc` hold the pages of `new` (in place, so callers keep their handle)."""
    n = doc.page_count
    doc.insert_pdf(new)
    doc.delete_pages(list(range(n)))
    new.close()


# ----------------------------------------------------------------------------- sorting
def printed_number(page):
    """Best guess at the page number printed in the header/footer, or None."""
    h = page.rect.height
    words = page.get_text("words")
    for band in ((h * 0.9, h), (0, h * 0.1)):  # footer first, then header
        line = " ".join(w[4] for w in sorted((w for w in words if band[0] <= (w[1] + w[3]) / 2 <= band[1]), key=lambda w: (round(w[1]), w[0])))
        for pat in (r"^\W*(\d{1,4})\W*$", r"\bpage\s+(\d{1,4})\b", r"\b(\d{1,4})\s+(?:of|/)\s+\d{1,4}\b", r"(?:^|\s)[-–—]\s*(\d{1,4})\s*[-–—](?:\s|$)",
                    r"(?:^|\s)(\d{1,4})$"):
            m = re.search(pat, line, re.I)
            if m:
                return int(m.group(1))
    return None


def is_blank(page, text_min=1):
    """True if a page has no text, images or meaningful drawings."""
    if len(page.get_text().strip()) >= text_min or page.get_images() or len(page.get_drawings()) > 2:
        return False
    return True


def sort_pages(doc, by="number", reverse_=False):
    """by: number (printed page number) | size | orientation | text | blank_last | duplex (fronts then reversed backs -> interleave)."""
    n = doc.page_count
    if by == "number":
        nums = [printed_number(doc[i]) for i in range(n)]
        if all(x is None for x in nums):
            raise PdfToolsError("no printed page numbers found")
        key, last = [], 0.0
        for x in nums:  # pages without a number stay right after the previous numbered page
            last = float(x) if x is not None else last + 0.001
            key.append(last)
        order = sorted(range(n), key=lambda i: (key[i], i))
    elif by == "size":
        order = sorted(range(n), key=lambda i: doc[i].rect.width * doc[i].rect.height)
    elif by == "orientation":
        order = sorted(range(n), key=lambda i: doc[i].rect.width > doc[i].rect.height)
    elif by == "text":
        order = sorted(range(n), key=lambda i: -len(doc[i].get_text()))
    elif by == "blank_last":
        order = sorted(range(n), key=lambda i: is_blank(doc[i]))
    elif by == "duplex":  # a single-sided scan of a double-sided stack: 1,3,5.. then 6,4,2.. -> 1,2,3,4,5,6
        half = (n + 1) // 2
        fronts, backs = list(range(half)), list(range(n - 1, half - 1, -1))
        order = [p for pair in zip(fronts, backs + [None] * (len(fronts) - len(backs))) for p in pair if p is not None]
    else:
        raise PdfToolsError(f"unknown sort '{by}'")
    if reverse_:
        order.reverse()
    doc.select(order)
    return f"sorted pages by {by}"
