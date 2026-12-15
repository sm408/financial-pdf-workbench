"""Scan cleanup: normalise, auto-rotate, deskew, crop margins, remove blank pages."""

import io
import os
import re
import shutil
import subprocess
import tempfile
import pymupdf

from .errors import PAPER, PdfToolsError
from .pagespec import parse_pages
from .ordering import _replace, is_blank


# ----------------------------------------------------------------------------- align / clean
def normalize(doc, size="A4", orient="auto", fit="contain", margin=0, pages="all"):
    """Align every page to one paper size: scale to fit (contain), fill (cover) or stretch, centred.

    size: A4/A3/A5/Letter/Legal/Tabloid | 'first' (match page 1) | (w, h) points | 'WxH' mm.
    orient: keep | portrait | landscape | auto (each page keeps its own orientation).
    """
    n = doc.page_count
    sel = set(parse_pages(pages, n))
    if isinstance(size, str) and size.lower() == "first":
        tw, th = doc[0].rect.width, doc[0].rect.height
    elif isinstance(size, (list, tuple)):
        tw, th = size
    elif isinstance(size, str) and re.fullmatch(r"\d+(?:\.\d+)?x\d+(?:\.\d+)?", size.lower()):
        a, b = (float(x) * 72 / 25.4 for x in size.lower().split("x"))
        tw, th = a, b
    else:
        tw, th = PAPER[str(size).upper()]
    out = pymupdf.open()
    for i in range(n):
        src = doc[i]
        if i not in sel:
            out.insert_pdf(doc, from_page=i, to_page=i)
            continue
        sw, sh = src.rect.width, src.rect.height
        w, h = (tw, th)
        land = sw > sh if orient in ("auto", "keep") else orient == "landscape"
        if (land and w < h) or (not land and w > h):
            w, h = h, w
        page = out.new_page(width=w, height=h)
        box = pymupdf.Rect(margin, margin, w - margin, h - margin)
        if fit == "stretch":
            rect = box
        else:
            k = (max if fit == "cover" else min)(box.width / sw, box.height / sh)
            rect = pymupdf.Rect(box.x0 + (box.width - sw * k) / 2, box.y0 + (box.height - sh * k) / 2,
                                box.x0 + (box.width + sw * k) / 2, box.y0 + (box.height + sh * k) / 2)
        page.show_pdf_page(rect, doc, i, clip=None)
    _replace(doc, out)
    return f"aligned {len(sel)} page(s) to {tw:.0f}×{th:.0f} pt"


def _tesseract():
    for c in (shutil.which("tesseract"), r"C:\Program Files\Tesseract-OCR\tesseract.exe", "/usr/bin/tesseract"):
        if c and os.path.exists(c):
            return c
    return None


def auto_rotate(doc, pages="all"):
    """Turn sideways / upside-down pages upright. Text pages use the text direction; scans use Tesseract's orientation detector."""
    fixed = 0
    for i in parse_pages(pages, doc.page_count):
        pg = doc[i]
        turn = None
        words = pg.get_text("dict")
        rm = pymupdf.Matrix(pg.rotation_matrix.a, pg.rotation_matrix.b, pg.rotation_matrix.c, pg.rotation_matrix.d, 0, 0)  # as displayed
        from collections import Counter
        votes = Counter()  # displayed text direction, weighted by how much text runs that way
        for b in words["blocks"]:
            if b["type"] == 0:
                for l in b["lines"]:
                    ch = sum(len(s["text"]) for s in l["spans"])
                    if ch > 3:
                        d = pymupdf.Point(l["dir"]) * rm
                        votes[(round(d[0]), round(d[1]))] += ch
        if sum(votes.values()) >= 12:
            (dx, dy), _ = votes.most_common(1)[0]
            turn = {(1, 0): 0, (0, -1): 90, (-1, 0): 180, (0, 1): 270}.get((dx, dy))  # text runs up => page must turn clockwise 90
            if turn:
                pg.set_rotation((pg.rotation + turn) % 360)
                fixed += 1
            continue
        tess = _tesseract()
        if not tess:
            continue
        with tempfile.TemporaryDirectory() as tmp:
            png = os.path.join(tmp, "p.png")
            pg.get_pixmap(dpi=100).save(png)
            r = subprocess.run([tess, png, "-", "--psm", "0", "-l", "osd"], capture_output=True, text=True, timeout=60)
        m = re.search(r"Rotate:\s*(\d+)", r.stdout + r.stderr)
        if m and int(m.group(1)):
            pg.set_rotation((pg.rotation + int(m.group(1))) % 360)
            fixed += 1
    return f"auto-rotated {fixed} page(s)"


def deskew(doc, pages="all", max_angle=6.0):
    """Straighten slightly tilted scans (rebuilds those pages as images). Needs numpy + Pillow."""
    try:
        import numpy as np
        from PIL import Image
    except ImportError:
        raise PdfToolsError("deskew needs numpy and Pillow")
    n, fixed = doc.page_count, 0
    sel = set(parse_pages(pages, n))
    out = pymupdf.open()
    for i in range(n):
        pg = doc[i]
        if i not in sel or len(pg.get_text().strip()) > 20:  # text pages are not scans; leave them alone
            out.insert_pdf(doc, from_page=i, to_page=i)
            continue
        pix = pg.get_pixmap(dpi=150, colorspace=pymupdf.csGRAY)
        img = Image.frombytes("L", (pix.width, pix.height), pix.samples)
        small = np.asarray(img.resize((img.width // 2, img.height // 2)).point(lambda v: 255 if v < 160 else 0), dtype=np.float32) / 255
        best, best_a = -1, 0.0
        for a in np.arange(-max_angle, max_angle + 0.01, 0.25):
            r = np.asarray(Image.fromarray((small * 255).astype("uint8")).rotate(a, resample=Image.BILINEAR), dtype=np.float32).sum(axis=1)
            score = float(np.var(r))
            if score > best:
                best, best_a = score, float(a)
        if abs(best_a) < 0.2:
            out.insert_pdf(doc, from_page=i, to_page=i)
            continue
        color = pg.get_pixmap(dpi=200)
        im = Image.frombytes("RGB", (color.width, color.height), color.samples).rotate(best_a, resample=Image.BICUBIC, fillcolor=(255, 255, 255))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=88)
        np_ = out.new_page(width=pg.rect.width, height=pg.rect.height)
        np_.insert_image(np_.rect, stream=buf.getvalue())
        fixed += 1
    _replace(doc, out)
    return f"deskewed {fixed} page(s)"


def crop_margins(doc, pages="all", margins=None, auto=False, pad=8):
    """Crop pages. margins=(left, top, right, bottom) in points, or auto=True to trim to the content + pad."""
    idx = parse_pages(pages, doc.page_count)
    for i in idx:
        pg = doc[i]
        r = pg.rect
        if auto:
            boxes = [pymupdf.Rect(b[:4]) for b in pg.get_text("blocks")] + [pymupdf.Rect(im["bbox"]) for im in pg.get_image_info()] \
                + [d["rect"] for d in pg.get_drawings() if d["rect"].width > 1 or d["rect"].height > 1]
            if not boxes:
                continue
            box = pymupdf.Rect(boxes[0])
            for b in boxes[1:]:
                box |= b
            box = (box + (-pad, -pad, pad, pad)) & r
        else:
            l, t, rr, b = margins
            box = pymupdf.Rect(r.x0 + l, r.y0 + t, r.x1 - rr, r.y1 - b)
        if box.width > 20 and box.height > 20:
            pg.set_cropbox(box)
    return f"cropped {len(idx)} page(s)"


def remove_blank(doc):
    """Delete blank pages (never all of them)."""
    blank = [i for i in range(doc.page_count) if is_blank(doc[i])]
    if not blank or len(blank) == doc.page_count:
        return "no blank pages removed"
    doc.delete_pages(blank)
    return f"removed {len(blank)} blank page(s)"
