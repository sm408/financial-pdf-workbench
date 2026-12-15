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
