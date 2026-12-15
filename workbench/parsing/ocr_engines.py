"""OCR engines for scanned pages.

Tesseract (via PyMuPDF) is the default. RapidOCR (PaddleOCR models on ONNX Runtime) is used for Chinese / Japanese / Korean pages when it is
installed (`pip install rapidocr onnxruntime`): it reads CJK scans and photographed pages far better than Tesseract.
OCR_ENGINE = auto (default) | tesseract | rapidocr   (environment variable; worker processes inherit it)
"""
import os
import re

import pymupdf

CJK_LANGS = re.compile(r"chi_sim|chi_tra|jpn|kor")
_engine = [None, False]          # (instance, tried)


def rapid_available():
    """True if RapidOCR is installed."""
    try:
        import rapidocr  # noqa: F401
        return True
    except Exception:
        return False


def choose(lang):
    """Pick the OCR engine (Tesseract or RapidOCR) for a language, honouring OCR_ENGINE."""
    mode = os.environ.get("OCR_ENGINE", "auto").lower()
    if mode == "tesseract":
        return "tesseract"
    if mode == "rapidocr" or (mode == "auto" and CJK_LANGS.search(lang or "")):
        return "rapidocr" if rapid_available() else "tesseract"
    return "tesseract"


def _rapid():
    if not _engine[1]:
        _engine[1] = True
        from rapidocr import RapidOCR
        _engine[0] = RapidOCR()
    return _engine[0]


def _font(text):
    return "china-s" if re.search(r"[぀-ヿ㐀-鿿가-힯]", text) else "helv"


def rapid_page(page, dpi=200):
    """One-page searchable PDF (invisible text over the page size) from RapidOCR, to be read like any text page."""
    res = _rapid()(page.get_pixmap(dpi=dpi).tobytes("png"))
    doc = pymupdf.open()
    out = doc.new_page(width=page.rect.width, height=page.rect.height)
    k = 72.0 / dpi
    for box, txt in zip(res.boxes if res.boxes is not None else [], res.txts or []):
        xs, ys = [float(p[0]) * k for p in box], [float(p[1]) * k for p in box]
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        font = _font(txt)
        fs = max(4.0, (y1 - y0) * 0.85)
        w = pymupdf.get_text_length(txt, fontname=font, fontsize=fs)
        if w > 0 and x1 - x0 > 0:
            fs = max(3.0, min(fs * 1.4, fs * (x1 - x0) / w))
        out.insert_text((x0, y1 - (y1 - y0) * 0.18), txt, fontname=font, fontsize=fs, render_mode=3)
    return doc


def tesseract_exe():
    """Path of the Tesseract command-line program, or None (then PyMuPDF's built-in OCR is used)."""
    import shutil
    base = os.path.dirname(os.environ.get("TESSDATA_PREFIX") or r"C:\Program Files\Tesseract-OCR\tessdata")
    for cand in (os.environ.get("TESSERACT_EXE"), shutil.which("tesseract"), os.path.join(base, "tesseract.exe"), os.path.join(base, "tesseract")):
        if cand and os.path.exists(cand):
            return cand
    return None


def tesseract_page(page, pix, lang, tessdata, psm=6):
    """Searchable one-page doc from the Tesseract program with an explicit page-segmentation mode (6 = one uniform block).

    Tables are read much better with --psm 6 than with the automatic mode, which can skip a whole row printed right under a rule.
    `pix` is the (cleaned) image of `page`; words come back as TSV boxes and are placed as invisible text at their position.
    Returns None when the program is missing or fails, so the caller can fall back.
    """
    import subprocess, tempfile
    exe = tesseract_exe()
    if not exe:
        return None
    k = page.rect.width / pix.width
    with tempfile.TemporaryDirectory() as tmp:
        png = os.path.join(tmp, "p.png")
        pix.save(png)
        try:
            r = subprocess.run([exe, png, "stdout", "-l", lang, "--psm", str(psm), "--tessdata-dir", tessdata, "tsv"], capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=120)
        except Exception:
            return None
    if r.returncode != 0 or not r.stdout:
        return None
    doc = pymupdf.open()
    out = doc.new_page(width=page.rect.width, height=page.rect.height)
    n = 0
    for line in r.stdout.splitlines()[1:]:
        c = line.split("\t")
        if len(c) < 12 or c[0] != "5" or not c[11].strip() or float(c[10]) < 0:
            continue
        x, y, w, h = (float(v) * k for v in c[6:10])
        txt, font = c[11].strip(), "helv"
        fs = max(4.0, h * 0.85)
        tw = pymupdf.get_text_length(txt, fontname=font, fontsize=fs)
        if tw > 0 and w > 0:
            fs = max(3.0, min(fs * 1.4, fs * w / tw))
        out.insert_text((x, y + h - h * 0.18), txt, fontname=font, fontsize=fs, render_mode=3)
        n += 1
    return doc if n else None
