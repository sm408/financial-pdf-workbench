"""RapidOCR path on a scanned Chinese page.  Run with the benchmark venv:  .venv/Scripts/python tests/unit/test_ocr_engines.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import pymupdf
from workbench.parsing import ocr_engines
from workbench.parsing.pdf_parser import parse_page

if not ocr_engines.rapid_available():
    print("SKIP: rapidocr not installed"); sys.exit(0)
src = pymupdf.open(os.path.join(os.path.dirname(os.path.dirname(__file__)), "fixtures", "lang", "zh.pdf"))
img = pymupdf.open()
pg = img.new_page(width=src[0].rect.width, height=src[0].rect.height)
pg.insert_image(pg.rect, pixmap=src[0].get_pixmap(dpi=200))           # a text-less (scanned) copy of the page
os.environ["OCR_ENGINE"] = "rapidocr"
res = parse_page(img[0], ocr_lang="chi_sim+eng")
text = " ".join(b.get("text", "") or " ".join(" ".join(r) for r in b.get("rows", [])) for b in res["blocks"])
print(text[:300])
ok = bool(__import__("re").search(r"[一-鿿]{4,}", text)) and any("rapidocr" in n.lower() or "OCR applied" in n for n in res["notes"])
print("PASS rapidocr reads CJK scan" if ok else "FAIL rapidocr reads CJK scan"); sys.exit(0 if ok else 1)
