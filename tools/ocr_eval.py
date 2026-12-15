"""Measure OCR accuracy on screenshots.  python tools/ocr_eval.py [--dpi 90 130] [--fixtures name ...]

Renders one-page table fixtures (tests/fixtures/tables) to images at screenshot-like resolutions, runs them through the Quick-scan path
(image -> PDF -> OCR parse) and scores how many of the native table's cells come back exactly: figure cells and all cells.
"""
import argparse
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import pymupdf  # noqa: E402

from workbench.api.scan import as_pdf  # noqa: E402
from workbench.parsing.pdf_parser import parse_page  # noqa: E402

FIG = re.compile(r"^[(+\-−]?\d[\d,. ]*[)%x*]*$")
DEFAULT = ["vinci_capital_employed", "vinci_income_statement", "vinci_cashflow", "vinci_ebitda_pct_columns", "vinci_airports_pl_band", "nyse_balance_sheet_leaders"]
norm = lambda c: re.sub(r"[\s ]+", "", c).replace("−", "-")


def cells(page):
    out = []
    for b in (x for x in parse_page(page)["blocks"] if x["type"] == "table"):
        out += [norm(c) for r in b["rows"] for c in r if c.strip()]
    return out


def score(truth, got):
    pool = list(got)
    hit = 0
    for c in truth:
        if c in pool:
            pool.remove(c)
            hit += 1
    return hit / max(1, len(truth))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dpi", type=int, nargs="*", default=[90, 130])
    ap.add_argument("--fixtures", nargs="*", default=DEFAULT)
    a = ap.parse_args()
    tot = {}
    for name in a.fixtures:
        src = pymupdf.open(os.path.join(ROOT, "tests", "fixtures", "tables", name + ".pdf"))[0]
        truth = cells(src)
        fig = [c for c in truth if FIG.match(c)]
        for dpi in a.dpi:
            png = src.get_pixmap(dpi=dpi).tobytes("png")
            t0 = time.time()
            got = cells(pymupdf.open(stream=as_pdf(png, "x.png"), filetype="pdf")[0])
            f, al = score(fig, got), score(truth, got)
            t = tot.setdefault(dpi, [0, 0, 0, 0.0])
            t[0] += f; t[1] += al; t[2] += 1; t[3] += time.time() - t0
            print(f"{name:30} {dpi:4d} dpi  figures {f:6.1%}  all cells {al:6.1%}  {time.time() - t0:.1f}s")
    for dpi, (f, al, n, secs) in tot.items():
        print(f"MEAN {dpi} dpi: figures {f / n:.1%}  all cells {al / n:.1%}  ({secs:.0f}s)")


if __name__ == "__main__":
    main()
