"""Two consecutive annual reports for a fictional company, with known restatements, for testing cross-year consolidation.

FY2023 filing: 2023 / 2022 / 2021 income statement, balance sheet at 2023 / 2022
FY2024 filing: 2024 / 2023 / 2022 income statement (2023 revenue RESTATED 1,000 -> 1,010), balance sheet at 2024 / 2023 (2023 cash/AR re-split),
               renamed line (Property and equipment -> Property, plant and equipment) and a new line (Digital assets).
usage: python tools/make_acme.py [outdir]
"""
import os
import sys

import pymupdf

out = sys.argv[1] if len(sys.argv) > 1 else "tests/fixtures/acme"
os.makedirs(out, exist_ok=True)

IS = {  # year -> (product, service, cogs, rd, sga, interest, tax)
    2021: (700, 200, 500, 100, 150, 10, 30), 2022: (800, 250, 560, 120, 160, 12, 40), 2023: (850, 150, 600, 130, 170, 15, 20),
    "2023r": (860, 150, 600, 130, 170, 15, 22), 2024: (900, 300, 650, 140, 180, 14, 45)}
BS = {  # year -> (cash, ar, inv, prepaid, ppe, goodwill, digital, ap, accrued, ltd, apic, re)
    2022: (300, 150, 100, 50, 400, 100, 0, 120, 80, 300, 400, 200), 2023: (320, 160, 110, 60, 450, 100, 0, 130, 90, 330, 420, 230),
    "2023r": (325, 155, 110, 60, 450, 100, 0, 130, 90, 330, 420, 230), 2024: (400, 180, 120, 60, 480, 100, 40, 150, 100, 360, 440, 330)}


def is_rows(v):
    p, s, c, rd, sga, i, t = v
    rev, gp = p + s, p + s - c
    op = gp - rd - sga
    pbt = op - i
    return [("Revenues", "section", None), ("Product revenue", "line", p), ("Service revenue", "line", s), ("Total revenues", "total", rev),
            ("Total cost of revenues", "total", c), ("Gross profit", "total", gp), ("Operating expenses", "section", None), ("Research and development", "line", rd),
            ("Selling, general and administrative", "line", sga), ("Total operating expenses", "total", rd + sga), ("Income from operations", "total", op),
            ("Interest expense", "line", i), ("Income before income taxes", "total", pbt), ("Provision for income taxes", "line", t), ("Net income", "total", pbt - t)]


def bs_rows(v, ppe_label, digital):
    cash, ar, inv, pre, ppe, gw, dig, ap, acc, ltd, apic, re_ = v
    tca = cash + ar + inv + pre
    ta = tca + ppe + gw + dig
    tcl = ap + acc
    tl = tcl + ltd
    te = apic + re_
    rows = [("Assets", "section", None), ("Current assets", "section", None), ("Cash and cash equivalents", "line", cash), ("Accounts receivable, net", "line", ar),
            ("Inventory", "line", inv), ("Prepaid and other current assets", "line", pre), ("Total current assets", "total", tca), (ppe_label, "line", ppe), ("Goodwill", "line", gw)]
    if digital:
        rows.append(("Digital assets, net", "line", dig))
    rows += [("Total assets", "total", ta), ("Liabilities", "section", None), ("Current liabilities", "section", None), ("Accounts payable", "line", ap),
             ("Accrued liabilities", "line", acc), ("Total current liabilities", "total", tcl), ("Long-term debt", "line", ltd), ("Total liabilities", "total", tl),
             ("Stockholders' equity", "section", None), ("Additional paid-in capital", "line", apic), ("Retained earnings", "line", re_),
             ("Total stockholders' equity", "total", te), ("Total liabilities and stockholders' equity", "total", tl + te)]
    return rows


def draw(page, title, years, rows, instant):
    page.insert_text((200, 60), "Acme Robotics, Inc.", fontsize=12, fontname="hebo")
    page.insert_text((190, 78), title, fontsize=11, fontname="hebo")
    page.insert_text((235, 94), "(in millions)", fontsize=9)
    xs = [350, 450, 550]
    if not instant:
        page.insert_text((xs[1] - 52, 130), "Year Ended December 31,", fontsize=9, fontname="hebo")
    for x, y in zip(xs, years):
        t = f"December 31, {y}" if instant else str(y)
        page.insert_text((x - pymupdf.get_text_length(t, "hebo", 9), 148), t, fontsize=9, fontname="hebo")
    top = 156
    for i, (lab, kind, val) in enumerate(rows):
        y = top + i * 18
        if i % 2 == 0:
            page.draw_rect(pymupdf.Rect(40, y, 560, y + 18), color=None, fill=(0.9, 0.94, 1))
        fn = "hebo" if kind in ("section", "total") else "helv"
        indent = 0 if (kind == "section" and lab in ("Assets", "Liabilities", "Revenues")) or (kind == "total" and not instant and lab not in ("Total revenues",)) else 14
        page.insert_text((50 + indent, y + 13), lab, fontsize=9, fontname=fn)
        if val is not None:
            for x, v in zip(xs, val if isinstance(val, tuple) else (val,)):
                s = f"{v:,}"
                page.insert_text((x - pymupdf.get_text_length(s, fn, 9), y + 13), s, fontsize=9, fontname=fn)


def filing(fy, path):
    d = pymupdf.open()
    c = d.new_page()
    for i in range(6):
        c.insert_text((72, 90 + i * 18), "Acme Robotics, Inc." if i % 2 == 0 else "Annual Report on Form 10-K for the fiscal year ended December 31, %d" % fy, fontsize=12)
    c.insert_text((72, 230), "Acme Robotics, Inc. (Nasdaq: ACME) — 100 Robot Way, San Jose, CA 95112 — Tel: (408) 555-0100", fontsize=9)
    if fy == 2023:
        isy, isv = [2023, 2022, 2021], [IS[2023], IS[2022], IS[2021]]
        bsy, bsv, lab, dig = [2023, 2022], [BS[2023], BS[2022]], "Property and equipment, net", False
    else:
        isy, isv = [2024, 2023, 2022], [IS[2024], IS["2023r"], IS[2022]]
        bsy, bsv, lab, dig = [2024, 2023], [BS[2024], BS["2023r"]], "Property, plant and equipment, net", True
    rows = bs_rows(bsv[0], lab, dig)
    for i, r in enumerate(rows):                     # merge the per-year value tuples
        if r[2] is not None:
            rows[i] = (r[0], r[1], tuple(bs_rows(v, lab, dig)[i][2] for v in bsv))
    draw(d.new_page(), "Consolidated Balance Sheets", bsy, rows, True)
    rows = is_rows(isv[0])
    for i, r in enumerate(rows):
        if r[2] is not None:
            rows[i] = (r[0], r[1], tuple(is_rows(v)[i][2] for v in isv))
    draw(d.new_page(), "Consolidated Statements of Operations", isy, rows, False)
    d.save(path)


filing(2023, f"{out}/acme-fy2023.pdf")
filing(2024, f"{out}/acme-fy2024.pdf")
print("written", sorted(os.listdir(out)))
