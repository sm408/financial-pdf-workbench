"""Pure-function tests for the table clean-up helpers (merged header spans, wrapped labels, vertically merged cells).  python tests/unit/test_table_cleaning.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from workbench.parsing.pdf_parser.cells import _merge_split_columns, _merge_wrapped_labels
from workbench.parsing.pdf_parser.rows import _fill_bands

failed = 0
def check(name, cond, extra=""):
    global failed; print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else "")); failed += (not cond)

# header spanning two grid columns: positives and "(negatives)" clustered apart
rows = [["(in € millions)", "30 Jun. 2026", "30 Jun. 2026", "Δ", "Δ"],
        ["Concessions", "49,323", "", "", "+422"],
        ["WCR", "(17,869)", "", "-2,497", ""],
        ["multiple", "", "1.6x", "", ""]]
out, _ = _merge_split_columns([list(r) for r in rows])
check("identical complementary headers merge", out[0] == ["(in € millions)", "30 Jun. 2026", "Δ"] and out[2] == ["WCR", "(17,869)", "-2,497"] and out[3] == ["multiple", "1.6x", ""], out)
both = [["", "2025", "2025"], ["a", "1", "2"], ["b", "3", "4"]]
check("columns with values in the same row stay apart", _merge_split_columns([list(r) for r in both])[0] == both)

# wrapped label: tail on the next row
r = [["Item", "2025"], ["Non-current assets - Energy, Construction and", "30,183"], ["misc.", ""], ["Capital employed", "61,637"]]
out, _ = _merge_wrapped_labels([list(x) for x in r])
check("label tail rejoins the row above", [x[0] for x in out] == ["Item", "Non-current assets - Energy, Construction and misc.", "Capital employed"], out)
r = [["Item", "2025"], ["Total brand", "5"], ["Assets", ""], ["Cash", "3"]]
check("a real heading is not swallowed", len(_merge_wrapped_labels([list(x) for x in r])[0]) == 4)
r = [["Item", "2025"], ["Revenue and", "5"], ["o/w minority interests", ""]]
check("'o/w' rows are kept apart", len(_merge_wrapped_labels([list(x) for x in r])[0]) == 3)

# vertically merged cells: band between two rules is one record
rows = [["ANA", "Portugal", "", "72.5"], ["", "", "Concession", ""], ["(10 airports)", "", "", ""], ["Of which Lisbon", "", "", "36.1"],
        ["Japan Kansai", "", "", "54.3"], ["", "", "Concession", ""]]
mids = [100, 110, 120, 130, 160, 170]
kept = _fill_bands(rows, mids, [140], [1], [2])
res = [rows[i] for i in kept]
check("value-only line moves to its label; continuation joins; spans fill", [r[:3] for r in res] == [["ANA (10 airports)", "Portugal", "Concession"], ["Of which Lisbon", "Portugal", "Concession"], ["Japan Kansai", "", "Concession"]], res)
check("figures untouched", [r[3] for r in res] == ["72.5", "36.1", "54.3"])
rows = [["Lyon", "France", "", "10.7"], ["Annecy", "", "n.a.", ""]]
_fill_bands(rows, [100, 110], [], [1], [2])
check("a value on a record's own line is not copied down", rows[0][2] == "" and rows[1][2] == "n.a.", rows)
print(f"\n{failed} failed" if failed else "\nall passed"); sys.exit(1 if failed else 0)
