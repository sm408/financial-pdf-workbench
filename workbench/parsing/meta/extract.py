"""Entry point for document metadata extraction."""

import re

from .language import detect_language
from .currency import detect_currencies, detect_scale
from .periods import detect_periods
from .entity import detect_doctype, detect_entity, detect_identifiers
from .contacts import detect_contacts, detect_country


# ----------------------------------------------------------------------------- driver
def _pdf_date(s):
    m = re.match(r"D:(\d{4})(\d{2})?(\d{2})?", s or "")
    return "-".join(x for x in m.groups() if x) if m else (s or None)


def extract(native, pages, file_size=None):
    """native: PyMuPDF doc.metadata + page_count; pages: parse_pdf page dicts (blocks with text / tables)."""
    texts, table_years, big = [], [], []
    scanned = 0
    for p in pages:
        parts = []
        for b in p["blocks"]:
            if b["type"] == "text":
                parts.append(b["text"])
            elif b["type"] == "table":
                parts += [" ".join(r) for r in b["rows"][:3]]
                if b.get("meta"):
                    table_years += [c["year"] for c in b["meta"]["columns"] if c.get("year")]
        texts.append("\n".join(parts))
        scanned += any("scanned" in n for n in p["notes"])
    full, head = "\n".join(texts), "\n".join(texts[:3])
    lines = [l for l in head.split("\n")]
    p1 = [b for b in (pages[0]["blocks"] if pages else []) if b["type"] == "text" and b["label"] in ("heading", "text")]
    if p1:
        sizes = sorted(b["size"] for b in p1)
        mx, med = sizes[-1], sizes[len(sizes) // 2]
        if mx >= 1.3 * med:  # only a real title: clearly larger than the page's body text
            big = [(re.sub(r"\s+", " ", b["text"]).strip(), 0) for b in p1 if b["size"] >= mx * 0.95 and 3 < len(b["text"]) < 80 and len(b["text"].split()) <= 8
                   and not re.search(r"annual report|form 10|securities|exchange commission|table of contents|^\d+$", b["text"], re.I)][:2]
    lang = detect_language(full)
    cur = detect_currencies(full)
    contacts = detect_contacts(lines + texts[-1].split("\n")[:40] if texts else lines, head + "\n" + (texts[-1] if texts else ""))
    return {
        "document": {"type": detect_doctype(head), "pages": native.get("page_count"), "file_size": file_size, "title": native.get("title") or None,
                     "author": native.get("author") or None, "creator": native.get("creator") or None, "producer": native.get("producer") or None,
                     "created": _pdf_date(native.get("creationDate")), "modified": _pdf_date(native.get("modDate")), "encrypted": bool(native.get("encryption")),
                     "page_size_pt": native.get("page_size"), "scanned_pages": scanned, "text_pages": len(pages) - scanned},
        "entity": detect_entity(lines, native, big, full.split("\n")), "identifiers": detect_identifiers(head),
        "periods": detect_periods(full, table_years), "currencies": cur, "scale": detect_scale(full),
        "contacts": contacts, "country": detect_country(head + "\n" + full[:20000], contacts, cur, lang), "language": lang,
    }
