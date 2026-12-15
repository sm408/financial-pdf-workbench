"""Statements in the major reporting languages: negatives, titles, units, dates, line items; plus a real Japanese half-year report end to end.
Offline, a few seconds.  python tests/unit/test_multilingual.py"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from workbench.finance import concepts, financial, structure  # noqa: E402
from workbench.finance.structure.columns import parse_date  # noqa: E402
from workbench.parsing.meta import detect_doctype, detect_scale  # noqa: E402
from workbench.parsing.pdf_parser import parse_pdf  # noqa: E402

failed = 0


def check(name, cond, extra=""):
    global failed
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
    failed += (not cond)


# ---- negative numbers and digit styles
for text, eu, want in [("△4,960", False, -4960), ("▲4,960", False, -4960), ("△ 4,960", False, -4960), ("（4,960）", False, -4960), ("(4,960)", False, -4960),
                       ("−4,960", False, -4960), ("－4,960", False, -4960), ("４，９６０", False, 4960), ("4.960-", True, -4960), ("(4.960)", True, -4960),
                       ("(4 960)", False, -4960), ("4,960", False, 4960), ("(٤٬٩٦٠)", False, -4960), ("▲5%", False, None), ("①", False, None), ("1,234¹", False, None)]:
    got = financial.to_number(text, eu)
    check(f"number {text!r} -> {want}", got == want, got)

# ---- per language: balance-sheet title, units line, total-assets label, column date
D = "2026-09-30"
LANGS = [
    ("Japanese", "【中間連結貸借対照表】", "(単位：百万円)", 1e6, "資産の部合計", "当中間連結会計期間 (2026年９月30日)"),
    ("Chinese (simplified)", "合并资产负债表", "单位：百万元", 1e6, "资产总计", "2026年9月30日"),
    ("Chinese (traditional)", "綜合財務狀況表", "單位：千元", 1e3, "資產總額", "2026年9月30日"),
    ("Korean", "연결 재무상태표", "(단위: 백만원)", 1e6, "자산총계", "2026년 9월 30일"),
    ("German", "Konzernbilanz", "in Mio. €", 1e6, "Summe Aktiva", "30.09.2026"),
    ("French", "Bilan consolidé", "en millions d'euros", 1e6, "Total de l'actif", "30 septembre 2026"),
    ("Spanish", "Estado de situación financiera consolidado", "en millones de euros", 1e6, "Total del activo", "30 de septiembre de 2026"),
    ("Portuguese", "Balanço patrimonial consolidado", "em milhares de reais", 1e3, "Total do ativo", "30 de setembro de 2026"),
    ("Italian", "Situazione patrimoniale consolidata", "in milioni di euro", 1e6, "Totale attivo", "30 settembre 2026"),
    ("Dutch", "Geconsolideerde balans", "in miljoenen euro's", 1e6, "Totaal activa", "30 september 2026"),
    ("Russian", "Отчет о финансовом положении", "в млн руб.", 1e6, "Итого активов", "30 сентября 2026"),
    ("Polish", "Skonsolidowane sprawozdanie z sytuacji finansowej", "w tys. zł", 1e3, "Aktywa razem", "30 września 2026"),
    ("Turkish", "Konsolide finansal durum tablosu", "milyon TL", 1e6, "Toplam varlıklar", "30 eylül 2026"),
    ("Indonesian", "Laporan posisi keuangan konsolidasian", "dalam jutaan rupiah", 1e6, "Jumlah aset", "30 September 2026"),
    ("Vietnamese", "Bảng cân đối kế toán hợp nhất", "Đơn vị: triệu đồng", 1e6, "Tổng cộng tài sản", "ngày 30 tháng 9 năm 2026"),
    ("Thai", "งบแสดงฐานะการเงินรวม", "หน่วย: ล้านบาท", 1e6, "รวมสินทรัพย์", None),
    ("Arabic", "قائمة المركز المالي الموحدة", "بملايين الريالات", 1e6, "إجمالي الموجودات", None),
]
for lang, title, units, mult, total, date in LANGS:
    check(f"{lang}: balance-sheet title", financial.statement_type(title, []) == "balance_sheet", financial.statement_type(title, []))
    sc = detect_scale(units)
    check(f"{lang}: units x{mult:,.0f}", sc["multiplier"] == mult, sc)
    got = concepts.match(total, "balance_sheet")
    check(f"{lang}: total assets line", got == "TotalAssets", got)
    if date:
        check(f"{lang}: column date", str(parse_date(date)) == D, parse_date(date))

# ---- the other statements
for title, want in [("【中間連結損益計算書】", "income_statement"), ("【中間連結損益計算書及び中間連結包括利益計算書】", "income_statement"), ("【中間連結包括利益計算書】", "comprehensive_income"),
                    ("【中間連結キャッシュ・フロー計算書】", "cash_flow"), ("連結株主資本等変動計算書", "equity_statement"), ("연결 손익계산서", "income_statement"),
                    ("연결 현금흐름표", "cash_flow"), ("合并利润表", "income_statement"), ("合并现金流量表", "cash_flow"),
                    ("Отчет о движении денежных средств", "cash_flow"), ("Отчет о прибылях и убытках", "income_statement"),
                    ("Laporan arus kas konsolidasian", "cash_flow"), ("قائمة التدفقات النقدية", "cash_flow"),
                    ("(中間連結貸借対照表関係)", "table"), ("(中間連結キャッシュ・フロー計算書関係)", "table")]:
    check(f"title {title} -> {want}", financial.statement_type(title, []) == want, financial.statement_type(title, []))

# ---- things that must not be mistaken for something else
check("an amount in prose is not a unit", detect_scale("売上高は5,000億円に達した")["multiplier"] == 1)
check("quarterly report is not half-year", detect_doctype("第3 四半期報告書") == "Quarterly report", detect_doctype("第3 四半期報告書"))
check("half-year report", detect_doctype("半期報告書") == "Interim / half-year report")
check("半年度报告 is not annual", detect_doctype("2026年半年度报告") == "Interim / half-year report")
check("a period range is named by its end", str(parse_date("(自 2026年４月１日 至 2026年９月30日)")) == D)

# ---- end to end: pages 41-46 of Japan Post Holdings' half-year report (balance sheet, income, comprehensive income, cash flow)
res = parse_pdf(os.path.join(ROOT, "tests", "fixtures", "multilingual", "jp_half_year_statements.pdf"))
res["filename"] = "jp.pdf"
doc = structure.build(res, None, True, None)
st = {t["statement"]: t for t in doc["tables"] if t["statement"] != "table"}
check("JP: four statements found", {"balance_sheet", "income_statement", "comprehensive_income", "cash_flow"} <= set(st), sorted(st))
bs, cf = st.get("balance_sheet"), st.get("cash_flow")
if bs and cf:
    row = lambda t, label: next((r for r in t["rows"] if r["label"] == label and r["values"]), {"values": {}})
    check("JP: balance sheet spans both pages", bs.get("pages") == [1, 2], bs.get("pages"))
    check("JP: cash flow spans both pages", cf.get("pages") == [5, 6], cf.get("pages"))
    check("JP: figures are in millions of yen", bs["multiplier"] == 1e6 and bs["currency"] == "JPY", (bs["multiplier"], bs["currency"]))
    check("JP: balance-sheet periods", [c["key"] for c in bs["columns"]] == ["2026-03-31", "2026-09-30"], [c["key"] for c in bs["columns"]])
    check("JP: cash-flow periods", [c["key"] for c in cf["columns"]] == ["H1-2025", "H1-2026"], [c["key"] for c in cf["columns"]])
    check("JP: treasury stock is negative in both columns", row(bs, "自己株式")["values"] == {"2026-03-31": -252296, "2026-09-30": -151956}, row(bs, "自己株式"))
    check("JP: loan-loss provision is negative", row(bs, "貸倒引当金")["values"] == {"2026-03-31": -5789, "2026-09-30": -5964}, row(bs, "貸倒引当金"))
    check("JP: total assets", row(bs, "資産の部合計")["values"] == {"2026-03-31": 289864524, "2026-09-30": 279980152}, row(bs, "資産の部合計"))
    check("JP: footnote marks are out of the labels", bool(row(bs, "貯金")["values"]))
    c = doc["summary"]["checks"]
    check("JP: validation checks run and none fail", c["pass"] >= 15 and c["fail"] == 0, c)

print(f"\n{failed} failed" if failed else "\nall passed")
sys.exit(1 if failed else 0)
