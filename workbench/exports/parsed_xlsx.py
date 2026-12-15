"""Excel export: one sheet per parsed table (real numbers, not text), plus an Overview sheet with the PDF meta."""
import io
import re

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from workbench.finance import financial

TYPE_SHORT = {"balance_sheet": "BS", "income_statement": "IS", "cash_flow": "CF", "equity_statement": "EQ",
              "comprehensive_income": "CI", "table": "T"}
HEAD_FILL = PatternFill("solid", fgColor="1F2937")
HEAD_FONT = Font(bold=True, color="FFFFFF")
SECTION_FILL = PatternFill("solid", fgColor="E8EEF9")
TOP = Border(top=Side(style="thin"))
INT_FMT, PCT_FMT = '#,##0;(#,##0);"–"', "0%;(0%);\"–\""


def _num_format(text):
    m = re.search(r"\.(\d+)", text)
    d = len(m.group(1)) if m else 0
    return '#,##0.' + "0" * d + ';(#,##0.' + "0" * d + ');"–"' if d else INT_FMT


def _put(ws, row, col, text, value, is_total):
    """Write one cell: a number with a sensible format when the text is a figure, else the text itself."""
    c = ws.cell(row=row, column=col)
    t = (text or "").strip()
    if value is not None and t:
        pct = bool(re.search(r"%\s*$", t))
        if pct:
            c.value, c.number_format = value / 100, (r"0.0%;(0.0%);\"–\"" if re.search(r"\.\d", t) else PCT_FMT)
        else:
            c.value, c.number_format = value, _num_format(t)
        c.alignment = Alignment(horizontal="right")
    else:
        c.value = t or None
    if is_total:
        c.font = Font(bold=True)
        c.border = TOP
    return c


def _sheet_name(used, page, tid, stype):
    base = f"p{page}-{TYPE_SHORT.get(stype, 'T')}-{tid}"[:31]
    name, k = base, 2
    while name.lower() in used:
        name, k = f"{base[:28]}~{k}", k + 1
    used.add(name.lower())
    return name


def build(result, types=None, pages=None):
    """result: the parse JSON (as stored). types: optional set of statement types to keep. pages: optional (lo, hi)."""
    wb = Workbook()
    ov = wb.active
    ov.title = "Overview"
    used, index = {"overview"}, []
    for p in result["pages"]:
        if pages and not pages[0] <= p["page"] <= pages[1]:
            continue
        for b in p["blocks"]:
            if b["type"] != "table":
                continue
            m = b.get("meta") or {}
            stype = m.get("statement_type", "table")
            if types and stype not in types:
                continue
            name = _sheet_name(used, p["page"], b["id"], stype)
            ws = wb.create_sheet(name)
            title = m.get("title") or f"Table on page {p['page']}"
            ws["A1"], ws["A1"].font = f"{title}  ·  page {p['page']}", Font(bold=True, size=13)
            units = " ".join(x for x in (m.get("currency"), m.get("units")) if x)
            ws["A2"], ws["A2"].font = (m.get("units_note") or (f"Figures in {units}" if units else "")), Font(italic=True, color="666666")
            rows, data = b["rows"], (m.get("data") or [])
            for j, h in enumerate(rows[0], 1):
                c = ws.cell(row=4, column=j, value=h or None)
                c.fill, c.font = HEAD_FILL, HEAD_FONT
                c.alignment = Alignment(horizontal="left" if j == 1 else "center", vertical="center", wrap_text=True)
            for i, r in enumerate(rows[1:]):
                d = data[i] if i < len(data) else {}
                vals = d.get("values") or [financial.to_number(x) for x in r[1:]]
                total, section = bool(d.get("total")), d.get("kind") == "section"
                for j, text in enumerate(r, 1):
                    if j == 1:
                        c = ws.cell(row=5 + i, column=1, value=text or None)
                        if total or section:
                            c.font = Font(bold=True, italic=section)
                        if total:
                            c.border = TOP
                    else:
                        _put(ws, 5 + i, j, text, vals[j - 2] if j - 2 < len(vals) else None, total)
                if section:
                    for j in range(1, len(r) + 1):
                        ws.cell(row=5 + i, column=j).fill = SECTION_FILL
            ws.freeze_panes = "B5"
            ws.column_dimensions["A"].width = min(62, max(24, max((len(r[0]) for r in rows), default=0) + 2))
            for j in range(2, len(rows[0]) + 1):
                ws.column_dimensions[get_column_letter(j)].width = max(13, min(26, len(rows[0][j - 1]) // 2 + 4))
            ws.row_dimensions[4].height = 34
            index.append((name, p["page"], b["id"], stype, title, units, len(rows) - 1, len(rows[0]) - 1))

    meta = result.get("meta") or {}
    ent, per, cur, sc = meta.get("entity") or {}, meta.get("periods") or {}, meta.get("currencies") or {}, meta.get("scale") or {}
    lang, cty, doc, ct = meta.get("language") or {}, meta.get("country") or {}, meta.get("document") or {}, meta.get("contacts") or {}
    facts = [("File", result.get("filename")), ("Company", ent.get("name")), ("Document type", doc.get("type")), ("Pages", doc.get("pages")),
             ("Fiscal year", per.get("fiscal_year")), ("Period end", per.get("period_end")), ("Years covered", ", ".join(map(str, per.get("years") or []))),
             ("Reporting currency", cur.get("reporting")), ("Other currencies", ", ".join(c["code"] for c in (cur.get("detected") or [])[1:4])),
             ("Scale (base factor)", f"in {sc.get('primary')} (×{int(sc.get('multiplier', 1)):,})" if sc.get("detected") else "whole units"),
             ("Country", cty.get("name")), ("Language", lang.get("name")), ("Address", "; ".join(a["text"] for a in ct.get("addresses", [])[:2])),
             ("Phone", "; ".join(p["number"] for p in ct.get("phones", [])[:3])), ("Email / web", "; ".join((ct.get("emails") or []) + (ct.get("websites") or []))[:200])]
    ov["A1"], ov["A1"].font = "PDF overview", Font(bold=True, size=14)
    for i, (k, v) in enumerate(facts, 3):
        ov.cell(row=i, column=1, value=k).font = Font(bold=True)
        ov.cell(row=i, column=2, value=v if v not in ("", None) else "—")
    r0 = len(facts) + 5
    for j, h in enumerate(("Sheet", "Page", "Statement", "Title", "Units", "Rows", "Value columns"), 1):
        c = ov.cell(row=r0, column=j, value=h)
        c.fill, c.font = HEAD_FILL, HEAD_FONT
    for i, (name, page, tid, stype, title, units, nr, nc) in enumerate(index, 1):
        c = ov.cell(row=r0 + i, column=1, value=name)
        c.hyperlink, c.font = f"#'{name}'!A1", Font(color="1F4E9E", underline="single")
        for j, v in enumerate((page, stype.replace("_", " "), title, units, nr, nc), 2):
            ov.cell(row=r0 + i, column=j, value=v)
    for col, w in zip("ABCDEFG", (28, 54, 22, 40, 18, 8, 14)):
        ov.column_dimensions[col].width = w
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue(), len(index)
