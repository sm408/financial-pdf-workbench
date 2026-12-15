"""Parse one page: native text, OCR fallback for scans, region assembly."""

import os
import re
from statistics import median
import pymupdf
import pymupdf as fitz
from workbench.finance import financial
from workbench.parsing import meta

from workbench.parsing import ocr_engines
from .cells import TESSDATA, _inside, _with_header
from .rows import _find_tables
from .manual_layout import apply_override
from .confidence import annotate_page
from .ocr_repair import repair_table


def ocr_languages():
    """Tesseract language packs installed on this machine."""
    try:
        return sorted(f[:-12] for f in os.listdir(TESSDATA) if f.endswith(".traineddata") and f != "osd.traineddata")
    except OSError:
        return []


OCR_PREP = os.environ.get("OCR_PREP", "enhance")      # enhance (default) | none   - image clean-up before Tesseract
OCR_FILL = os.environ.get("OCR_FILL", "1") != "0"     # second pass (Tesseract --psm 6) that only adds words the automatic pass missed
OCR_TARGET_PX = int(os.environ.get("OCR_TARGET_PX", "3200"))   # long side to upscale small screenshots to


def _erase_rules(img):
    """Paint out long thin ruling lines (table borders, underlines under headers).  Tesseract treats a text line touching a rule as
    graphics and drops it - the first row right under a header rule disappears.  Thick dark bands (filled headers) are left alone."""
    import numpy as np
    from PIL import Image
    a = np.array(img)
    dark = a < 140
    H, W = a.shape

    def runs(mask, need, thick_max):
        """Indices of lines (rows of `mask`) whose longest dark run >= need and that form a stripe thinner than thick_max."""
        cand = [i for i in np.flatnonzero(mask.sum(axis=1) >= need)
                if (lambda r: len(r) and (np.diff(np.flatnonzero(np.diff(np.concatenate(([0], r.view(np.int8), [0]))) != 0)).reshape(-1)[::2].max()) >= need)(mask[i])]
        out, i = [], 0
        while i < len(cand):
            j = i
            while j + 1 < len(cand) and cand[j + 1] - cand[j] <= 1:
                j += 1
            if cand[j] - cand[i] + 1 <= thick_max:
                out += list(range(max(0, cand[i] - 1), cand[j] + 2))
            i = j + 1
        return out

    rows = runs(dark, int(0.25 * W), max(8, int(0.008 * H)))
    cols = runs(dark.T, int(0.20 * H), max(8, int(0.008 * W)))
    if rows:
        a[[r for r in rows if r < H], :] = 255
    if cols:
        a[:, [c for c in cols if c < W]] = 255
    return Image.fromarray(a)


def _ocr_pixmap(page):
    """The page as an image for OCR.  Screenshots and phone photos are small and soft: upscale to a size Tesseract reads well
    (about 300 dpi), convert to grey, stretch the contrast and sharpen.  Never downscales; the page size is preserved."""
    pix = page.get_pixmap(dpi=200)
    if OCR_PREP == "none":
        return pix
    from PIL import Image, ImageFilter, ImageOps
    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples) if pix.n == 3 else Image.frombytes("RGBA", (pix.width, pix.height), pix.samples).convert("RGB")
    long_side = max(img.size)
    # the page's own raster (if it is one big image) tells the true source resolution; render from it instead of resampling a render
    infos = page.get_image_info(xrefs=True)
    if len(infos) == 1 and fitz.Rect(infos[0]["bbox"]).get_area() > 0.9 * page.rect.get_area() and infos[0].get("xref"):
        try:
            src = Image.open(__import__("io").BytesIO(page.parent.extract_image(infos[0]["xref"])["image"])).convert("RGB")
            if max(src.size) < long_side:
                img = src.resize(img.size, Image.LANCZOS) if False else src            # keep the native pixels, enlarge below
        except Exception:
            pass
    k = max(1.0, OCR_TARGET_PX / max(img.size))
    if k > 1.05:
        img = img.resize((round(img.width * k), round(img.height * k)), Image.LANCZOS)
    img = ImageOps.autocontrast(ImageOps.grayscale(img), cutoff=1).filter(ImageFilter.UnsharpMask(radius=2, percent=120, threshold=3))
    img = _erase_rules(img).convert("RGB")         # (pdfocr returns no text for a grey pixmap)
    out = pymupdf.Pixmap(pymupdf.csRGB, img.width, img.height, img.tobytes(), False)
    out.set_dpi(round(img.width / page.rect.width * 72), round(img.height / page.rect.height * 72))     # so the OCR page keeps the page's size
    return out


def _ocr_page(page, lang="eng"):
    """Return a searchable one-page doc made by OCR-ing a scanned page."""
    if ocr_engines.choose(lang) == "rapidocr":
        return ocr_engines.rapid_page(page)
    pix = _ocr_pixmap(page)
    base = pymupdf.open("pdf", pix.pdfocr_tobytes(language=lang, tessdata=TESSDATA))
    if OCR_FILL:      # Tesseract's automatic layout analysis can skip a whole line (e.g. a row right under a rule): read again as one block, add only what is missing
        extra = ocr_engines.tesseract_page(page, pix, lang, TESSDATA, 6)
        if extra is not None:
            _add_missing_words(base[0], extra[0])
    return base


def _add_missing_words(base, extra):
    """Insert into `base` (an OCR page) every word of `extra` whose centre is not on a word `base` already has."""
    have = [pymupdf.Rect(w[:4]) + (-2, -2, 2, 2) for w in base.get_text("words")]
    for w in extra.get_text("words"):
        cx, cy = (w[0] + w[2]) / 2, (w[1] + w[3]) / 2
        if any(r.x0 <= cx <= r.x1 and r.y0 <= cy <= r.y1 for r in have):
            continue
        h, tw = w[3] - w[1], pymupdf.get_text_length(w[4], fontname="helv", fontsize=max(4.0, (w[3] - w[1]) * 0.85))
        fs = max(4.0, h * 0.85)
        if tw > 0 and w[2] - w[0] > 0:
            fs = max(3.0, min(fs * 1.4, fs * (w[2] - w[0]) / tw))
        base.insert_text((w[0], w[3] - h * 0.18), w[4], fontname="helv", fontsize=fs, render_mode=3)


_NON_LATIN = re.compile(r"[\u0400-\u04ff\u0600-\u06ff\u0e00-\u0e7f\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")   # Cyrillic, Arabic, Thai, kana, Han, Hangul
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
    tables = _find_tables(page, words_ok=scanned)
    if override:
        tables = apply_override(page, tables, override)
    if scanned:                                          # OCR text: fix one-character figure slips using the rest of each column
        fixed = sum(repair_table(t["rows"])[1] for t in tables)
        if fixed:
            notes.append(f"OCR: {fixed} figure(s) corrected from their column's pattern")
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
        if not meta.get("title") or not meta.get("units"):
            # CJK and other non-Latin filings often rule the statement title and the units line into the table's own box
            top = t["bbox"][1]
            near = page.get_text("text", clip=pymupdf.Rect(0, max(0, top - 170), pw, top + 45))
            if _NON_LATIN.search(near):
                alt = financial.enrich(rows, near)
                if not meta.get("title") and alt["title"]:
                    meta.update(title=alt["title"], statement_type=alt["statement_type"])
                if not meta.get("units") and alt["units"]:
                    meta.update(units=alt["units"], multiplier=alt["multiplier"], currency=meta.get("currency") or alt["currency"])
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
