"""Tables whose column headings carry no date (segments, categories) must still show their figures.
Offline, about a second.  python tests/unit/test_table_values.py"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from workbench.finance import structure  # noqa: E402
from workbench.parsing.pdf_parser import parse_pdf  # noqa: E402

failed = 0


def check(name, cond, extra=""):
    global failed
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
    failed += (not cond)


def build(rows, **block):
    page = {"page": 1, "width": 600, "height": 800, "blocks": [{"type": "table", "bbox": [50, 50, 550, 300], "rows": rows, **block}]}
    return structure.build({"filename": "t.pdf", "meta": {}, "pages": [page]})["tables"][0]


def shown(t):
    return [c["label"] for c in t["columns"]], {r["label"]: list(r["values"].values()) for r in t["rows"]}


cols, vals = shown(build([["", "Customers", "Other revenue", "External"],
                          ["Postal", "1,096,758", "4,951", "1,101,709"],
                          ["Bank", "97,456", "1,299,628", "1,397,085"]]))
check("headings without a date become columns", cols == ["Customers", "Other revenue", "External"], cols)
check("their figures are values", vals.get("Postal") == [1096758, 4951, 1101709], vals)

cols, vals = shown(build([["", "Plant", "Land"], ["North", "17,37,000", "2,03,06,000"], ["South", "4,20,000", "7,20,00,000"]]))
check("Indian digit grouping is not a note reference", len(cols) == 2 and len(vals.get("North", [])) == 2, (cols, vals))

t = build([["", "Ref", "2025", "2024"], ["Cash", "2g", "1,200", "1,100"], ["Debt", "14", "900", "800"], ["Leases", "9, 12", "300", "250"]])
check("a column of note references stays out of the values", len(t["columns"]) == 2 and all(c["period"] for c in t["columns"]), t["columns"])

t = build([["", "City", "Country"], ["AUT1", "Vienna", "Austria"], ["FRA1", "Paris", "France"]])
check("a text table gets no value columns", not t["columns"] and not any(r["values"] for r in t["rows"]), t["columns"])

cols, vals = shown(build([["Revenue by segment", "1,096,758", "4,951", "1,101,709"],
                          ["Bank", "97,456", "1,299,628", "1,397,085"],
                          ["Insurance", "10,279", "2,871,329", "2,881,608"]]))
check("a first row of figures with no header above it is kept as data", vals.get("Revenue by segment") == [1096758, 4951, 1101709], vals)

# the real table this was reported on: page 62 of a Japanese half-year report, two segment tables with text-only headers
res = parse_pdf(os.path.join(ROOT, "tests", "fixtures", "multilingual", "jp_segment_revenue.pdf"))
tables = structure.build(dict(res, filename="jp.pdf"))["tables"]
check("both segment tables are found", len(tables) == 2, len(tables))
for t, first in zip(tables, ([1096758, 4951, 1101709], [1070117, 3970, 1074088])):
    cols, rows = [c["label"] for c in t["columns"]], t["rows"]
    check(f"{t['table_id']}: Japanese headings", cols == ["顧客との契約から 生じる収益", "その他の収益", "外部顧客に対する 経常収益"], cols)
    check(f"{t['table_id']}: first row is the postal segment with its figures", rows[0]["label"] == "郵便・物流事業セグメント" and list(rows[0]["values"].values()) == first, rows[0])
    check(f"{t['table_id']}: every row has values", len(rows) == 13 and all(r["values"] for r in rows), len(rows))

print(f"\n{failed} failed" if failed else "\nall passed")
sys.exit(1 if failed else 0)
