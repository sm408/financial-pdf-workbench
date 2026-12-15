"""Parse one page: native text, OCR fallback for scans, region assembly."""

import os
import re
from statistics import median
import pymupdf
import pymupdf as fitz
from workbench.finance import financial
from workbench.parsing import meta

from .cells import TESSDATA, _inside, _with_header
from .rows import _find_tables
from .manual_layout import apply_override
from .confidence import annotate_page


def ocr_languages():
    """Tesseract language packs installed on this machine."""
    try:
        return sorted(f[:-12] for f in os.listdir(TESSDATA) if f.endswith(".traineddata") and f != "osd.traineddata")
    except OSError:
        return []


def _ocr_page(page, lang="eng"):
    """Return a searchable one-page doc made by OCR-ing a scanned page."""
    from workbench.parsing import ocr_engines
    if ocr_engines.choose(lang) == "rapidocr":
        return ocr_engines.rapid_page(page)
    pix = page.get_pixmap(dpi=200)
    return pymupdf.open("pdf", pix.pdfocr_tobytes(language=lang, tessdata=TESSDATA))


SPREAD_MIN_WIDTH = 1100        # pt: A3 landscape (1191) / tabloid (1224) double pages; slides and A4 landscape are far narrower


def _scale_override(ov, k):
    """A drawn layout (page coordinates) expressed in the coordinates of the OCR copy of the page (k times larger)."""
    if not ov or abs(k - 1) < 1e-6:
        return ov
    sc = lambda v: None if v is None else [round(x * k, 1) for x in v]
    return {"tables": [{**t, "bbox": sc(t.get("bbox")), "cols": sc(t.get("cols")) or [], "rows": sc(t.get("rows"))} for t in (ov.get("tables") or [])]}


def _is_spread(page):
    """A double-page spread: wide, landscape, nothing printed across the centre line and text on both halves."""
    r = page.rect
    if r.width < SPREAD_MIN_WIDTH or r.width < r.height:
        return False
    mid, words = r.width / 2, page.get_text("words")
    left = sum(w[2] <= mid + 3 for w in words)
    return left >= 25 and len(words) - left >= 25 and sum(w[0] < mid - 3 and w[2] > mid + 3 for w in words) <= 1


def _parse_spread(page, ocr_lang):
    """Parse the two halves of a spread as separate pages (so side-by-side tables are not fused) and merge the regions."""
    r, blocks, notes = page.rect, [], []
    orig = pymupdf.Rect(page.cropbox)
    try:
        for x0, x1 in ((0, r.width / 2), (r.width / 2, r.width)):
            page.set_cropbox(pymupdf.Rect(x0, 0, x1, r.height))
            half = _parse_page(page, ocr_lang=ocr_lang)
            for b in half["blocks"]:
                bb = b["bbox"]
                b["bbox"] = [round(bb[0] + x0, 1), bb[1], round(bb[2] + x0, 1), bb[3]]
                blocks.append(b)
            notes += half["notes"]
    finally:
        page.set_cropbox(orig)
    # a right-hand page without a title of its own continues the left one ("Statement of Changes in Equity" over both pages)
    halves = [[b for b in blocks if (b["bbox"][0] + b["bbox"][2]) / 2 < r.width / 2], [b for b in blocks if (b["bbox"][0] + b["bbox"][2]) / 2 >= r.width / 2]]
    top = lambda hs: [b for b in hs if b["type"] == "text" and b.get("label") == "heading" and b["bbox"][1] < 0.35 * r.height]
    if top(halves[0]) and not top(halves[1]):
        title = " ".join(b["text"] for b in top(halves[0]))
        for b in halves[1]:
            if b["type"] == "table" and len(b["rows"]) >= 10 and (b.get("meta") or {}).get("statement_type") == "table":
                alt = financial.enrich(b["rows"], title)
                if alt.get("statement_type") in ("equity_statement", "cash_flow"):
                    b["meta"] = alt
    for i, b in enumerate(blocks):
        b["id"] = i
    return annotate_page({"width": r.width, "height": r.height, "blocks": blocks, "notes": notes + ["double-page spread: halves parsed separately"]})


def parse_page(page, ocr=True, scanned=False, ocr_lang="eng", override=None):
    """Parse one page into labelled regions; OCRs scanned pages and applies manual layout overrides."""
    if not scanned and not override and _is_spread(page):
        return _parse_spread(page, ocr_lang)
    return _parse_page(page, ocr, scanned, ocr_lang, override)


def _parse_page(page, ocr=True, scanned=False, ocr_lang="eng", override=None):
    notes = []
    if not scanned and ocr and len(page.get_text().strip()) < 20:
        try:
            odoc = _ocr_page(page, ocr_lang)
            res = _parse_page(odoc[0], ocr=False, scanned=True, override=_scale_override(override, odoc[0].rect.width / page.rect.width))
            sx, sy = page.rect.width / res["width"], page.rect.height / res["height"]
            for blk in res["blocks"]:
                x0, y0, x1, y1 = blk["bbox"]
                blk["bbox"] = [round(x0 * sx, 1), round(y0 * sy, 1), round(x1 * sx, 1), round(y1 * sy, 1)]
            res.update(width=page.rect.width, height=page.rect.height)
            res["notes"].append(f"scanned page: OCR applied ({ocr_lang})")
            return annotate_page(res)
        except Exception as e:  # tesseract missing etc.
            notes.append(f"OCR failed ({ocr_lang}): {e}")
    textpage = None
    tables = _find_tables(page)
    if override:
        tables = apply_override(page, tables, override)
    pw, ph = page.rect.width, page.rect.height
    blocks = [{"type": "table", "bbox": t["bbox"], "rows": t["rows"], "header": t["rows"][0], "detection": t["strategy"],
               **({"styles": t["styles"]} if t.get("styles") else {}), **({"header_paths": t["hpaths"]} if t.get("hpaths") else {})}
              for t in tables]

    if not scanned:
        for im in page.get_image_info(xrefs=True):
            bb = fitz.Rect(im["bbox"]) & page.rect
            if bb.width < 24 or bb.height < 24:
                continue
            blocks.append({"type": "image", "bbox": tuple(bb), "xref": im.get("xref", 0)})

    d = page.get_text("dict", textpage=textpage) if textpage else page.get_text("dict")
    spans = [s for b in d["blocks"] if b["type"] == 0 for l in b["lines"] for s in l["spans"] if s["text"].strip()]
    body = median([s["size"] for s in spans]) if spans else 10
    for b in d["blocks"]:
        if b["type"] != 0:
            continue
        bb = tuple(b["bbox"])
        if any(_inside(bb, t["bbox"]) for t in tables):
            continue
        sp = [s for l in b["lines"] for s in l["spans"] if s["text"].strip()]
        if not sp:
            continue
        text = "\n".join(re.sub(r"\s+", " ", " ".join(s["text"] for s in l["spans"])).strip()
                         for l in b["lines"]).strip()
        size = max(s["size"] for s in sp)
        bold = all(s["flags"] & 16 or "bold" in s["font"].lower() for s in sp)
        if bb[3] < ph * 0.06 or bb[1] > ph * 0.94:
            label = "header_footer"
        elif size >= body * 1.2 or (bold and len(text) < 120 and "\n" not in text):
            label = "heading"
        else:
            label = "text"
        blocks.append({"type": "text", "label": label, "bbox": bb, "text": text, "size": round(size, 1)})

    for t in tables:
        if not t["numeric"]:
            continue
        above = [b for b in blocks if b["type"] == "text" and b["bbox"][3] <= t["bbox"][1] + 4
                 and b["bbox"][1] >= t["bbox"][1] - 170]
        above.sort(key=lambda b: b["bbox"][1])
        rows = _with_header(t)
        meta = financial.enrich(rows, "\n".join(b["text"] for b in above))
        if meta.get("statement_type") == "table" and len(rows) >= 10:
            # a big table far below its statement title ("Statement of Changes in Equity" over sub-tables A. / B.): fall back to the
            # nearest heading in the top third of the page, which is where primary-statement titles are printed
            heads = [b for b in blocks if b["type"] == "text" and b.get("label") == "heading" and b["bbox"][3] <= t["bbox"][1] + 4 and b["bbox"][1] < 0.35 * ph]
            if heads:
                alt = financial.enrich(rows, max(heads, key=lambda b: b["bbox"][1])["text"])
                if alt.get("statement_type") != "table":
                    meta = alt
        for b in blocks:
            if b["type"] == "table" and b["bbox"] == t["bbox"]:
                b["meta"] = meta
    blocks.sort(key=lambda x: (round(x["bbox"][1] / 4), x["bbox"][0]))
    for i, b in enumerate(blocks):
        b["id"] = i
        b["bbox"] = [round(v, 1) for v in b["bbox"]]
    out = {"width": pw, "height": ph, "blocks": blocks, "notes": notes}
    return out if scanned else annotate_page(out)   # a scanned page is scored by its caller, once the OCR note is attached
