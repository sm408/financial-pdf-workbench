"""OCR accuracy vs ground truth: pages with a real text layer are rendered to images, OCR'd, and scored against that text layer.

usage: python bench/ocr_accuracy.py <pdf> <page> [page ...]      (run with the venv that has rapidocr)
"""
import os
import re
import sys
import time
from collections import Counter

import pymupdf

TESSDATA = os.environ.get("TESSDATA_PREFIX") or r"C:\Program Files\Tesseract-OCR\tessdata"
NUM = re.compile(r"^\(?-?[$]?[\d.,]*\d[\d.,]*\)?%?$")


def score(truth, got):
    t, g = Counter(truth), Counter(got)
    hit = sum((t & g).values())
    rec, prec = hit / max(1, sum(t.values())), hit / max(1, sum(g.values()))
    return rec, prec, (2 * rec * prec / (rec + prec) if rec + prec else 0)


def tess(png, lang="eng"):
    t = time.perf_counter()
    pix = pymupdf.Pixmap(png)
    words = pymupdf.open("pdf", pix.pdfocr_tobytes(language=lang, tessdata=TESSDATA))[0].get_text("words")
    return [w[4] for w in words], time.perf_counter() - t


def rapid(eng, png):
    t = time.perf_counter()
    r = eng(png, return_word_box=True)
    return [w[0] for line in (r.word_results or []) for w in line], time.perf_counter() - t


from rapidocr import RapidOCR  # noqa: E402

eng = RapidOCR()
doc = pymupdf.open(sys.argv[1])
print(f"{'page':>4} | {'engine':9} | {'time':>5} | {'all tokens R/P':>14} | {'numbers R/P':>12} | F1 all / numbers")
for pn in map(int, sys.argv[2:]):
    page = doc[pn - 1]
    truth = [w[4] for w in page.get_text("words")]
    png = f"logs/ocr/acc_p{pn}.png"
    page.get_pixmap(dpi=200).save(png)
    for name, (got, dt) in (("tesseract", tess(png)), ("paddle", rapid(eng, png))):
        r, p, f = score(truth, got)
        nr, np_, nf = score([x for x in truth if NUM.match(x)], [x for x in got if NUM.match(x)])
        print(f"{pn:>4} | {name:9} | {dt:4.1f}s | {r:6.0%} /{p:5.0%} | {nr:5.0%} /{np_:4.0%} | {f:.0%} / {nf:.0%}")
