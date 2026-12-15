"""Quick-scan upload conversion and layout-editor geometry (offline, no server).  python tests/unit/test_scan_layout.py"""
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
import pymupdf
from fastapi import HTTPException
from workbench.api.scan import as_pdf
from workbench.parsing import fitz_helpers
from workbench.parsing.pdf_parser import guess_layout, ocr_languages, parse_page

failed = 0
def check(name, cond, extra=""):
    global failed; print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else "")); failed += (not cond)

src = pymupdf.open(os.path.join(ROOT, "tests", "fixtures", "tables", "vinci_capital_employed.pdf"))[0]

# --- layout guess: column lines sit in white gaps and never cut a word of a table-like line
tbl = [b for b in parse_page(src)["blocks"] if b["type"] == "table"][0]
g = guess_layout(src, tbl["bbox"])
words = src.get_text("words", clip=pymupdf.Rect(tbl["bbox"]))
cut = [(c, w[4]) for c in g["cols"] for w in words if w[0] < c < w[2]]
check("guessed column lines cut no word", not cut, cut[:3])
check("four value columns separated", len(g["cols"]) >= 4, g["cols"])
check("row lines are at least 5 pt apart", all(b - a >= 5 for a, b in zip(g["rows"], g["rows"][1:])), g["rows"])

# --- upload conversion
png = src.get_pixmap(dpi=100).tobytes("png")
pdf = as_pdf(png, "shot.png")
d = pymupdf.open(stream=pdf, filetype="pdf")
check("an image becomes a one-page PDF", len(d) == 1 and pdf.startswith(b"%PDF"))
check("a PDF passes through unchanged", as_pdf(pdf, "a.pdf") == pdf)
try:
    as_pdf(b"hello world", "notes.txt"); check("garbage is refused", False)
except HTTPException as e:
    check("garbage is refused", e.status_code == 400)

# --- scanned page: the layout tools work on the OCR text, and drawn areas survive OCR parsing
if "eng" in ocr_languages():
    pg = d[0]
    view, k = fitz_helpers._words_view("test", 1, pg)
    check("an image page is analysed through its OCR copy", k > 0 and len(view.get_text().strip()) > 50, k)
    auto = [b for b in parse_page(pg)["blocks"] if b["type"] == "table"]
    check("OCR finds the table", len(auto) == 1 and len(auto[0]["rows"]) >= 10, [len(b["rows"]) for b in auto])
    gg = fitz_helpers._guess_any("test", 1, pg, auto[0]["bbox"])
    check("columns are guessed on the OCR text", len(gg["cols"]) >= 4, gg["cols"])
    drawn = [b for b in parse_page(pg, override={"tables": [{"bbox": auto[0]["bbox"], "cols": gg["cols"], "rows": None}]})["blocks"] if b["type"] == "table"]
    check("a drawn layout is applied to a scanned page", len(drawn) == 1 and drawn[0]["detection"] == "manual", [b["detection"] for b in drawn])
else:
    print("SKIP OCR checks (no English Tesseract data)")
print(f"\n{failed} failed" if failed else "\nall passed"); sys.exit(1 if failed else 0)
