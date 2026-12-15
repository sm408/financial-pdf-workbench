"""Cut one-page fixtures out of library PDFs for golden table tests.  python tools/make_table_fixtures.py

Each CASES entry becomes tests/fixtures/tables/<name>.pdf (a single page).  Then run
`python tests/unit/test_table_golden.py --update` to (re)record what the engine produces, review the diff, and commit both.
"""
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pymupdf  # noqa: E402

from workbench.core import db  # noqa: E402

# name: (filename substring, 1-based page)
CASES = {
    "vinci_income_statement": ("2026-vinci-h1", 13), "vinci_ebitda_pct_columns": ("2026-vinci-h1", 29), "vinci_cashflow": ("2026-vinci-h1", 31),
    "vinci_capital_employed": ("2026-vinci-h1", 35), "vinci_airports_pl_band": ("2026-vinci-h1", 60), "vinci_airports_network": ("2026-vinci-h1", 62),
    "vinci_divisional_fy": ("2026-vinci-h1", 32), "vinci_divisional_lfl": ("2026-vinci-h1", 26), "vinci_highways_traffic": ("first-quarter", 62),
    "vinci_airports_network_q1": ("first-quarter", 56), "vinci_airports_pl_q1": ("first-quarter", 54), "cn_stacked_header": ("7a412fe8", 177),
    "vinci_segment_total_column": ("vinci-half-year", 36), "tsla_exhibit_index": ("NASDAQ_TSLA", 102), "nyse_exhibit_index": ("NYSE_OI", 114),
    "nyse_balance_sheet_leaders": ("NYSE_OI", 60), "nyse_toc_leaders": ("NYSE_OI", 4), "cn_undertakings": ("7a412fe8", 34),
    "tsla_exhibit_wrapped_number": ("NASDAQ_TSLA", 105), "cn_bilingual_shareholders": ("7a412fe8", 8),
    "lse_spread_panels": ("LSE_RIGD", 144), "lse_spread_related_party": ("LSE_RIGD", 136), "lse_spread_cashflow": ("LSE_RIGD", 70),
    "vinci_delta_group_header": ("2026-vinci-h1", 28), "vinci_year_pair_cells": ("first-quarter", 64),
    "id_bilingual_statement": ("pertamina", 273),
}

con = sqlite3.connect(os.path.join(db.DATA, "app.db"))
out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tests", "fixtures", "tables")
os.makedirs(out, exist_ok=True)
for name, (sub, page) in CASES.items():
    row = con.execute("select id from documents where filename like ? and status='done' order by created desc", (f"%{sub}%",)).fetchone()
    if not row:
        print("missing", name)
        continue
    src = pymupdf.open(os.path.join(db.FILES, row[0] + ".pdf"))
    dst = pymupdf.open()
    dst.insert_pdf(src, from_page=page - 1, to_page=page - 1)
    dst.subset_fonts()
    dst.save(os.path.join(out, name + ".pdf"), garbage=4, deflate=True)
    print(f"{name}: {os.path.getsize(os.path.join(out, name + '.pdf')) // 1024} KB")
