"""Audit an exported tables workbook for parse errors, using only arithmetic the document itself must satisfy.

usage: python tools/analyze_xlsx.py <book.xlsx> [--detail N]
Checks: structure (blank headers, text in numeric columns, orphan values), "Total" rows vs the rows above, "Change $/%" columns vs the
year columns, and balance-sheet balance.
"""
import re
import sys
from collections import Counter, defaultdict

from openpyxl import load_workbook

path = sys.argv[1]
detail = int(sys.argv[sys.argv.index("--detail") + 1]) if "--detail" in sys.argv else 6
wb = load_workbook(path, data_only=True)
issues = defaultdict(list)          # kind -> [(sheet, message)]
checked = Counter()


def num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def close(a, b, rel=0.006, ab=1.0):
    return abs(a - b) <= max(ab, rel * max(abs(a), abs(b)))


for ws in wb.worksheets:
    if ws.title == "Overview":
        continue
    rows = [[c.value for c in r] for r in ws.iter_rows(min_row=4)]
    if len(rows) < 2:
        continue
    head, body = rows[0], rows[1:]
    ncol = len(head)
    title = ws["A1"].value or ""
    # ---------------- structure
    blank_hdr = [j for j in range(1, ncol) if not head[j]]
    if blank_hdr:
        issues["blank column header"].append((ws.title, f"{len(blank_hdr)} of {ncol - 1} value columns have no header: cols {blank_hdr[:5]}"))
    dup = [h for h, c in Counter(h for h in head[1:] if h).items() if c > 1]
    if dup:
        issues["duplicate column header"].append((ws.title, f"{dup[:3]}"))
    for j in range(1, ncol):
        col = [r[j] for r in body if j < len(r) and r[j] not in (None, "")]
        if not col:
            issues["empty column"].append((ws.title, f"column {j} ({head[j]!r}) has no values"))
            continue
        nums = sum(num(v) for v in col)
        if 0 < nums < len(col) and nums / len(col) >= 0.6:
            bad = [v for v in col if not num(v)][:3]
            issues["text in numeric column"].append((ws.title, f"col {j} {head[j]!r}: {len(col) - nums}/{len(col)} cells are text, e.g. {bad}"))
    for i, r in enumerate(body):
        if r[0] and re.fullmatch(r"[\s$(\-–—\d.,)%]+", str(r[0])) and any(num(v) for v in r[1:]):
            issues["number in label column"].append((ws.title, f"row {i + 1}: label {r[0]!r}"))
        if not r[0] and any(v not in (None, "") for v in r[1:]):
            issues["orphan values (no label)"].append((ws.title, f"row {i + 1}: {[v for v in r[1:] if v not in (None, '')][:4]}"))

    # ---------------- 'Total' rows = sum of the rows above them
    block, last_total = [], None
    for i, r in enumerate(body):
        label = str(r[0] or "")
        vals = r[1:]
        if not any(num(v) for v in vals):          # a section heading starts a new block
            block, last_total = [], None
            continue
        if re.match(r"\s*total\b", label, re.I) and block:
            for j in range(len(vals)):
                if not num(vals[j]):
                    continue
                col = [b[j] for b in block if j < len(b) and num(b[j])]
                opts = [sum(col)] + ([sum(col) + last_total[j]] if last_total and j < len(last_total) and num(last_total[j]) else [])
                if len(col) >= 2:
                    checked["total row cells"] += 1
                    if not any(close(vals[j], o) for o in opts):
                        issues["total != sum of rows above"].append((ws.title, f"row {i + 1} {label[:40]!r} col {j + 1}: total {vals[j]:,.0f} vs sum {opts[0]:,.0f}"))
            last_total, block = vals, []
        elif not re.search(r"%|margin|per share|percent", label, re.I):
            block.append(vals)
    # ---------------- Change $ / % columns
    names = [str(h or "") for h in head]
    for jd, h in enumerate(names):
        m = re.match(r"(\d{4}) vs\. (\d{4}) Change \$", h)
        if not m:
            continue
        a_col = next((j for j, x in enumerate(names) if re.search(rf"\b{m.group(1)}\b", x) and "vs" not in x and j), None)
        b_col = next((j for j, x in enumerate(names) if re.search(rf"\b{m.group(2)}\b", x) and "vs" not in x and j), None)
        pct_col = jd + 1 if jd + 1 < len(names) and "%" in names[jd + 1] else None
        if a_col is None or b_col is None:
            continue
        for i, r in enumerate(body):
            if all(num(r[k]) for k in (a_col, b_col, jd)):
                checked["change $ cells"] += 1
                if not close(r[a_col] - r[b_col], r[jd], rel=0.01, ab=1.5):
                    issues["change $ != year difference"].append((ws.title, f"row {i + 1} {str(r[0])[:40]!r}: {r[a_col]:,.0f} - {r[b_col]:,.0f} != {r[jd]:,.0f}"))
                if pct_col and num(r[pct_col]) and r[b_col]:
                    checked["change % cells"] += 1
                    if abs((r[a_col] - r[b_col]) / abs(r[b_col]) - r[pct_col]) > 0.012:
                        issues["change % != change/prior"].append((ws.title, f"row {i + 1} {str(r[0])[:40]!r}: {(r[a_col] - r[b_col]) / abs(r[b_col]):.1%} vs {r[pct_col]:.1%}"))
    # ---------------- balance sheet balances
    if "balance" in title.lower():
        ta = next((r for r in body if re.match(r"\s*total assets", str(r[0] or ""), re.I)), None)
        tl = next((r for r in body if re.match(r"\s*total liabilities and", str(r[0] or ""), re.I)), None)
        if ta and tl:
            for j in range(1, ncol):
                if num(ta[j]) and num(tl[j]):
                    checked["balance sheet columns"] += 1
                    if not close(ta[j], tl[j], rel=0.0001, ab=1):
                        issues["balance sheet does not balance"].append((ws.title, f"col {j}: assets {ta[j]:,.0f} vs liabilities+equity {tl[j]:,.0f}"))

print(f"{path}: {len(wb.worksheets) - 1} table sheets | checks run: {dict(checked)}\n")
if not issues:
    print("no issues found")
for kind, items in sorted(issues.items(), key=lambda kv: -len(kv[1])):
    sheets = len({s for s, _ in items})
    print(f"## {kind}: {len(items)} in {sheets} sheet(s)")
    for s, m in items[:detail]:
        print(f"   [{s}] {m}")
