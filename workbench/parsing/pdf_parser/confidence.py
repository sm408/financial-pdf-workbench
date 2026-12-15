"""Parse-confidence scores (0-1) for page regions, pages and whole documents.

These are *heuristics* that say how much a human should trust what the parser produced, so low scores can be
reviewed and fixed first.  They never change the data.

* text / heading  - native PDF text is exact (0.99); OCR text is scored from how "language-like" it is.
* table           - blend of: share of rows that look like real data rows (30%), share of figure cells that parse as
                    numbers (25%), share of cells that look like real words/figures rather than OCR junk (25%) and
                    whether the header row is complete (20%); damped for noisy detection and OCR pages.
* image           - no score (nothing was read from it).
* page            - mean of its scored regions; a scanned page where OCR found nothing scores low.

`annotate_page` is idempotent and works on stored results from older parses, so old documents get scores too.
"""

import re

from workbench.finance import financial

VERSION = 2                    # bump when the scoring changes: stored scores with an older version are recomputed
LOW, MID = 0.6, 0.8            # below LOW: review first; below MID: worth a look
_OK_CHARS = re.compile(r"[A-Za-z0-9\s.,;:%()\[\]/&'\"–—−$€£+*\-]")
_WORDISH = re.compile(r"[A-Za-z]{2,}|\d")


def level(conf):
    """'low' / 'mid' / 'high' band for a score (None stays None)."""
    if conf is None:
        return None
    return "low" if conf < LOW else "mid" if conf < MID else "high"


def _text_quality(text):
    """0-1 'looks like real language' score for OCR output: share of sane characters and word-like tokens."""
    if not text.strip():
        return 0.0
    clean = sum(bool(_OK_CHARS.match(c)) for c in text) / len(text)
    toks = text.split()
    wordish = sum(bool(_WORDISH.search(t)) for t in toks) / max(1, len(toks))
    return clean * (0.4 + 0.6 * wordish)


def _sane_cell(c):
    """A cell that reads as a figure or as ordinary text (not a string of stray symbols)."""
    if financial.to_number(c) is not None:
        return True
    clean = sum(bool(_OK_CHARS.match(ch)) for ch in c) / len(c)
    return clean >= 0.85 and bool(re.search(r"[A-Za-z0-9]", c))


def _table(block, ocr):
    rows = block.get("rows") or []
    if len(rows) < 2:
        return 0.3, ["too few rows"]
    why, body = [], rows[1:]
    multi = sum(sum(bool(str(c).strip()) for c in r) >= 2 for r in body) / len(body)
    if multi < 0.7:
        why.append("many rows have a single cell")
    cells = [str(c).strip() for r in body for c in r[1:] if str(c).strip()]
    fig = [c for c in cells if re.search(r"\d", c)]
    ok = sum(financial.to_number(c) is not None for c in fig) / len(fig) if fig else 1.0
    if ok < 0.85:
        why.append("some figures could not be read as numbers")
    allc = [str(c).strip() for r in rows for c in r if str(c).strip()]
    sane = sum(_sane_cell(c) for c in allc) / len(allc) if allc else 0.0
    if sane < 0.85:
        why.append("some cells look like OCR junk")
    head = sum(bool(str(c).strip()) for c in rows[0]) / max(1, len(rows[0]))
    if head < 0.6:
        why.append("header row is incomplete")
    conf = 0.3 * multi + 0.25 * ok + 0.25 * sane + 0.2 * head
    if block.get("detection") == "text":
        conf *= 0.9
        why.append("borderless table (layout inferred)")
    if ocr:
        conf *= 0.9
        why.append("scanned page (OCR)")
    if len(body) < 2:
        conf *= 0.85
        why.append("very small table")
    return conf, why


def annotate_page(page):
    """Add `conf`, `conf_why` to every region and `conf`, `ocr` to the page (in place; returns the page)."""
    ocr = bool(page.get("ocr")) or any("OCR applied" in n for n in page.get("notes", []))
    page["ocr"], page["conf_v"] = ocr, VERSION
    scored, weights = [], []
    for b in page["blocks"]:
        if b["type"] == "table":
            c, why = _table(b, ocr)
        elif b["type"] == "text":
            c = _text_quality(b.get("text", "")) * 0.92 if ocr else 0.99
            why = ["scanned page (OCR)"] + (["text looks garbled"] if ocr and c < LOW else []) if ocr else []
        else:
            b["conf"], b["conf_why"] = None, []
            continue
        b["conf"], b["conf_why"] = round(c, 2), why
        scored.append(c)
        weights.append(max(1, len(b.get("text", "")) if b["type"] == "text" else sum(len(r) for r in b["rows"]) * 6))
    if scored:
        page["conf"] = round(sum(c * w for c, w in zip(scored, weights)) / sum(weights), 2)
    else:
        page["conf"] = 0.3 if ocr else 1.0     # a scanned page with nothing recognised is suspicious; a blank/image page is fine
    return page


def document_confidence(pages):
    """Mean page confidence (0-1), plus the page numbers below the LOW threshold."""
    cs = [p["conf"] for p in pages if p.get("conf") is not None]
    return (round(sum(cs) / len(cs), 3) if cs else None), [p["page"] for p in pages if (p.get("conf") or 1) < LOW]


def ensure(result):
    """Make sure every page of a stored result carries current scores (older parses had none or an older formula)."""
    for p in result.get("pages", []):
        if p.get("conf_v") != VERSION:
            annotate_page(p)
    return result
