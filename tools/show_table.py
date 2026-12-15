"""Show how one page parses.  python tools/show_table.py <document-name-substring> <page> [--png out.png] [--rows N]

Prints every table the current engine finds on the page (shape, confidence, first rows) and optionally saves the page image,
so a table type can be compared with the PDF in seconds without re-parsing the document.
"""
import argparse
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ap = argparse.ArgumentParser()
ap.add_argument("name")
ap.add_argument("page", type=int)
ap.add_argument("--png")
ap.add_argument("--dpi", type=int, default=70)
ap.add_argument("--rows", type=int, default=8)
a = ap.parse_args()

import pymupdf  # noqa: E402
from workbench.core import db  # noqa: E402
from workbench.parsing.pdf_parser import parse_page  # noqa: E402

row = sqlite3.connect(os.path.join(db.DATA, "app.db")).execute("select id, filename from documents where filename like ? or folder||'/'||filename like ? order by created desc", (f"%{a.name}%", f"%{a.name}%")).fetchone()
if not row:
    sys.exit("no such document")
doc = pymupdf.open(os.path.join(db.FILES, row[0] + ".pdf"))
if a.png:
    doc[a.page - 1].get_pixmap(dpi=a.dpi).save(a.png)
p = parse_page(doc[a.page - 1])
for b in (x for x in p["blocks"] if x["type"] == "table"):
    print(f"-- {row[1]} p{a.page}  {len(b['rows'])}x{len(b['rows'][0])}  {b['detection']}  conf={b.get('conf')}  {b.get('conf_why') or ''}")
    for r in b["rows"][:a.rows]:
        print("  ", [c[:18] for c in r])
