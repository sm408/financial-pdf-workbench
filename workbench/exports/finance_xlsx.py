"""Excel export of the structured finance data: hierarchy-indented rows, period columns, concepts, failed checks highlighted, plus a tidy Facts sheet."""
import io
import re

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from workbench.finance import structure

HEAD = PatternFill("solid", fgColor="1F2937")
SECTION = PatternFill("solid", fgColor="E8EEF9")
BAD = PatternFill("solid", fgColor="FBD5D5")
EDIT = Font(italic=True, color="1F4E9E")
TOP = Border(top=Side(style="thin"))


def _fmt(measure, v):
    if measure == "pct":
        return '0.0"%";(0.0"%")'
    return '#,##0.00;(#,##0.00);"–"' if abs(v) < 1000 and v != int(v) else '#,##0;(#,##0);"–"'


def build(doc):
    """Build the finance workbook (overview, one sheet per table) and return its bytes."""
    wb = Workbook()
    ov = wb.active
    ov.title = "Overview"
    d = doc["document"]
    facts = [("File", d["file"]), ("Entity", d["entity"]["key"]), ("Name", d["entity"].get("name")), ("Fiscal year", d["fiscal_year"]), ("Period end", d["period_end"]),
             ("Currency", d["currency"]), ("Scale", d["scale"]), ("Language", d["language"]), ("Country", d["country"]), ("Tables", doc["summary"]["tables"]),
             ("Checks passed", doc["summary"].get("checks", {}).get("pass")), ("Checks flagged", doc["summary"].get("checks", {}).get("fail")), ("User corrections", d.get("corrections", 0))]
    ov["A1"], ov["A1"].font = "Finance export", Font(bold=True, size=14)
    for i, (k, v) in enumerate(facts, 3):
        ov.cell(row=i, column=1, value=k).font = Font(bold=True)
        ov.cell(row=i, column=2, value=v if v is not None else "—")
    r0 = len(facts) + 5
    for j, h in enumerate(("Sheet", "Table id", "Statement", "Title", "Page", "Rows", "Quality", "Edited"), 1):
        c = ov.cell(row=r0, column=j, value=h)
        c.fill, c.font = HEAD, Font(bold=True, color="FFFFFF")
    used, fact_rows = {"overview", "facts"}, []
    for i, t in enumerate(doc["tables"], 1):
        name, k = re.sub(r"[\[\]:*?/\\]", "-", t["table_id"])[:28], 2
        while name.lower() in used:
            name, k = f"{name[:25]}~{k}", k + 1
        used.add(name.lower())
        ws = wb.create_sheet(name)
        ws["A1"], ws["A1"].font = f"{t['table_id']} — {t['title'] or ''}".strip(" —"), Font(bold=True, size=13)
        ws["A2"], ws["A2"].font = f"Page {t['page']} · {(t['currency'] or '')} {t['units'] or 'reported units'}".strip(), Font(italic=True, color="666666")
        cols, depth = t["columns"], max([len(c["header"]) for c in t["columns"]] + [1])
        for li in range(depth):
            for j, c in enumerate(cols):
                h = c["header"][li - (depth - len(c["header"]))] if li >= depth - len(c["header"]) else None
                cell = ws.cell(row=4 + li, column=4 + j, value=h)
                cell.fill, cell.font, cell.alignment = HEAD, Font(bold=True, color="FFFFFF"), Alignment(horizontal="center", wrap_text=True)
        for j, h in enumerate(("Line item", "Concept", "Kind"), 1):
            c = ws.cell(row=4 + depth - 1, column=j, value=h)
            c.fill, c.font = HEAD, Font(bold=True, color="FFFFFF")
        bad = {(c["row_id"], c["period"]): c for c in t["checks"] if c["status"] == "fail"}
        for ri, r in enumerate(t["rows"]):
            row = 4 + depth + ri
            lab = ws.cell(row=row, column=1, value=r["label"] or None)
            lab.alignment = Alignment(indent=r["level"] - 1)
            if r["kind"] in ("section", "total"):
                lab.font = Font(bold=True)
            if r["kind"] == "section":
                for j in range(1, 4 + len(cols)):
                    ws.cell(row=row, column=j).fill = SECTION
            if r["kind"] == "total":
                for j in range(1, 4 + len(cols)):
                    ws.cell(row=row, column=j).border = TOP
            ws.cell(row=row, column=2, value=r["concept"])
            ws.cell(row=row, column=3, value=r["kind"])
            for j, c in enumerate(cols):
                v = r["values"].get(c["key"])
                if v is None:
                    continue
                cell = ws.cell(row=row, column=4 + j, value=v)
                cell.number_format, cell.alignment = _fmt(c["measure"], v), Alignment(horizontal="right")
                if r["kind"] == "total":
                    cell.font = Font(bold=True)
                if c["key"] in r.get("edits", []):
                    cell.font = EDIT
                b = bad.get((r["row_id"], c["key"]))
                if b:
                    cell.fill = BAD
                    cell.comment = Comment(f"{b['rule']}: expected {b['expected']}, got {b['actual']}", "validator")
            for c in cols:
                for k, v in r["values"].items():
                    if k == c["key"]:
                        fact_rows.append((d["entity"]["key"], t["table_id"], " > ".join(r["path"]), r["concept"], r["kind"], c["key"], c["period"], c["period_type"], c["measure"], v, t["currency"], t["units"]))
        ws.freeze_panes = ws.cell(row=4 + depth, column=4)
        ws.column_dimensions["A"].width = min(64, max(26, max((len(r["label"]) + 2 * r["level"] for r in t["rows"]), default=20) + 2))
        ws.column_dimensions["B"].width, ws.column_dimensions["C"].width = 22, 9
        for j in range(len(cols)):
            ws.column_dimensions[get_column_letter(4 + j)].width = 16
        q = t["quality"]
        for j, v in enumerate((name, t["table_id"], t["statement"], t["title"], t["page"], len(t["rows"]),
                               "n/a" if q["score"] is None else f"{q['score']:.0%} ({q['checks_failed']} flagged)", "yes" if t.get("edited") else ""), 1):
            c = ov.cell(row=r0 + i, column=j, value=v)
            if j == 1:
                c.hyperlink, c.font = f"#'{name}'!A1", Font(color="1F4E9E", underline="single")
    ft = wb.create_sheet("Facts")
    for j, h in enumerate(("entity", "table_id", "path", "concept", "kind", "period", "period_end", "period_type", "measure", "value", "currency", "units"), 1):
        c = ft.cell(row=1, column=j, value=h)
        c.fill, c.font = HEAD, Font(bold=True, color="FFFFFF")
    for i, fr in enumerate(fact_rows, 2):
        for j, v in enumerate(fr, 1):
            ft.cell(row=i, column=j, value=v)
    ft.freeze_panes, ft.auto_filter.ref = "A2", f"A1:L{max(2, len(fact_rows) + 1)}"
    ov.column_dimensions["A"].width, ov.column_dimensions["B"].width = 24, 38
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
