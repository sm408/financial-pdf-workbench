"""Compare OCR engines on image files:  python bench/ocr_compare.py img1.png [img2.png ...]
Tesseract (eng, chi_sim+eng) via PyMuPDF, and RapidOCR (Baidu PaddleOCR models, ONNX) if installed."""
import os
import sys
import time

import pymupdf

TESSDATA = os.environ.get("TESSDATA_PREFIX") or r"C:\Program Files\Tesseract-OCR\tessdata"


def tesseract(img, lang):
    t = time.perf_counter()
    pix = pymupdf.Pixmap(img)
    pdf = pymupdf.open("pdf", pix.pdfocr_tobytes(language=lang, tessdata=TESSDATA))
    txt = pdf[0].get_text().strip()
    return txt, time.perf_counter() - t


def rapid(engine, img):
    t = time.perf_counter()
    res = engine(img)
    items = list(zip(res.txts or [], [round(float(s), 2) for s in (res.scores or [])]))
    return items, time.perf_counter() - t


try:
    from rapidocr import RapidOCR
    t = time.perf_counter()
    eng = RapidOCR()
    print(f"RapidOCR init {time.perf_counter() - t:.1f}s")
except Exception as e:
    eng = None
    print("RapidOCR unavailable:", e)

for img in sys.argv[1:]:
    print("\n=====", img)
    for lang in ("eng", "chi_sim+eng"):
        txt, dt = tesseract(img, lang)
        print(f"-- Tesseract {lang} ({dt:.1f}s): {txt[:200]!r}")
    if eng:
        items, dt = rapid(eng, img)
        print(f"-- RapidOCR/PaddleOCR ({dt:.1f}s): {[(t, s) for t, s in items][:8]}")
