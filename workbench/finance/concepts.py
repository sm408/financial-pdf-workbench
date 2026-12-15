"""Standard line-item concepts (a small, growing, multilingual taxonomy) and statement codes.

match(label, statement, path) -> concept id or None.  Labels are normalised (lower-case, no footnote marks / punctuation).
Languages: English, Indonesian (bilingual Indonesian/English reports are common), German, French, Spanish, Chinese.
"""
import re
import unicodedata

from workbench.finance import i18n

STATEMENT_CODE = {"balance_sheet": "BS", "income_statement": "IS", "comprehensive_income": "CI", "cash_flow": "CF", "equity_statement": "EQ"}
BASIS = [("consolidated", r"consolidated|konsolidasi|konzern|consolid|合并"), ("parent", r"of the parent|parent (company|entity)( only)?|entitas induk|induk perusahaan|separate"),
         ("segment", r"segment")]

# (concept, statements that may contain it (None = any), regex on the normalised label)
_C = [
    # ---- income statement
    ("Revenue", "IS", r"^(total )?(net )?(revenues?|sales|net sales|turnover)( and other (operating )?income)?$|^penjualan dan pendapatan usaha( lainnya)?$|^pendapatan( usaha)?$|^umsatzerl[oö]se$|^chiffre d.affaires|^ventas$|^ingresos( ordinarios| de explotaci[oó]n)?$|^营业收入$|^营业总收入$"),
    ("CostOfRevenue", "IS", r"^(total )?cost of (revenues?|sales|goods sold)|^beban pokok( penjualan| pendapatan)|^herstellungskosten|^co[uû]t des ventes|^costo de ventas|^营业成本$"),
    ("GrossProfit", "IS", r"^gross (profit|margin|income)$|^total gross profit$|^laba bruto|^bruttoergebnis|^marge brute|^beneficio bruto|^毛利"),
    ("ResearchAndDevelopment", "IS", r"^research and development|^penelitian dan pengembangan|^forschung und entwicklung|^研发费用"),
    ("SellingGeneralAdministrative", "IS", r"^selling,? general and administrative|^general and administrative|^beban umum dan administrasi|^beban penjualan dan pemasaran|^vertriebs|^销售费用|^管理费用"),
    ("TotalOperatingExpenses", "IS", r"^total operating expenses|^jumlah beban usaha|^总费用"),
    ("OperatingIncome", "IS", r"^(income|loss|profit)( \(loss\))? from operations|^operating (income|profit|loss)|^laba (rugi )?usaha|^laba operasi|^betriebsergebnis|^r[eé]sultat d.exploitation|^营业利润"),
    ("InterestIncome", "IS", r"^interest income|^pendapatan (bunga|keuangan)|^zinsertr[aä]ge|^利息收入"),
    ("InterestExpense", "IS", r"^interest expense|^beban (bunga|keuangan)|^biaya (bunga|keuangan)|^zinsaufwand|^利息费用"),
    ("IncomeBeforeTax", "IS", r"income( \(loss\))? before (provision for )?(income )?taxes|^laba (rugi )?sebelum (beban )?pajak|^ergebnis vor steuern|^税前利润"),
    ("IncomeTaxExpense", "IS", r"^(provision for|benefit from|income tax)|^beban pajak( penghasilan)?|^pajak penghasilan|^ertragsteuern|^所得税"),
    ("NetIncome", "IS", r"^net (income|loss|earnings)( \(loss\))?$|^laba( rugi)? (bersih|tahun berjalan|periode berjalan)|^profit (for|of) the (year|period)|^jahres[uü]berschuss|^r[eé]sultat net|^净利润$"),
    ("NetIncomeAttributableToParent", None, r"attributable to (the )?(common )?(stockholders|shareholders|owners)|diatribusikan kepada pemilik|^净利润.*母公司"),
    ("EPSBasic", "IS", r"^basic( earnings per share)?$|(net income|earnings|profit).* per (common )?share.*basic|^laba per saham dasar|^unverw[aä]ssertes ergebnis"),
    ("EPSDiluted", "IS", r"^diluted( earnings per share)?$|(net income|earnings|profit).* per (common )?share.*diluted|^laba per saham dilusian"),
    ("WeightedSharesBasic", "IS", r"weighted.average.*(shares|stock).*basic|^basic.*weighted"),
    ("WeightedSharesDiluted", "IS", r"weighted.average.*(shares|stock).*diluted|^diluted.*weighted"),
    ("OtherComprehensiveIncome", "CI", r"^other comprehensive (income|loss)|^penghasilan komprehensif lain"),
    ("TotalComprehensiveIncome", "CI", r"^(total )?comprehensive (income|loss)|^jumlah (laba|penghasilan) komprehensif|^gesamtergebnis"),
    # ---- balance sheet
    ("Cash", "BS", r"^cash and cash equivalents|^kas dan setara kas|^zahlungsmittel|^tr[eé]sorerie|^efectivo y equivalentes|^货币资金|^现金及现金等价物"),
    ("ShortTermInvestments", "BS", r"^short.term investments|^investasi jangka pendek|^kurzfristige anlagen"),
    ("AccountsReceivable", "BS", r"^(accounts|trade) receivable|^piutang usaha|^forderungen aus lieferungen|^clients et comptes|^应收账款"),
    ("Inventory", "BS", r"^inventor(y|ies)|^persediaan|^vorr[aä]te|^stocks$|^inventarios|^存货"),
    ("TotalCurrentAssets", "BS", r"^total current assets|^jumlah aset lancar|^summe kurzfristige verm|^total de l.actif courant|^流动资产合计"),
    ("PropertyPlantEquipment", "BS", r"^property,? (plant,? )?and equipment|^aset tetap|^sachanlagen|^immobilisations corporelles|^固定资产"),
    ("Goodwill", "BS", r"^goodwill|^geschäfts- oder firmenwert|^商誉"),
    ("IntangibleAssets", "BS", r"^intangible assets|^aset tak berwujud|^immaterielle verm|^无形资产"),
    ("TotalAssets", "BS", r"^total assets|^jumlah aset(?! (?:tidak )?lancar)|^bilanzsumme|^summe aktiva|^total de l.actif$|^total del activo|^资产总计|^总资产"),
    ("AccountsPayable", "BS", r"^accounts payable|^trade payables|^utang usaha|^verbindlichkeiten aus lieferungen|^应付账款"),
    ("TotalCurrentLiabilities", "BS", r"^total current liabilities|^jumlah liabilitas jangka pendek|^summe kurzfristige schulden|^流动负债合计"),
    ("LongTermDebt", "BS", r"^long.term debt|^debt and finance leases, net of current|^utang jangka panjang|^pinjaman jangka panjang|^langfristige finanz"),
    ("TotalLiabilities", "BS", r"^total liabilities$|^jumlah liabilitas$|^summe schulden|^total del pasivo$|^负债合计"),
    ("RetainedEarnings", "BS", r"^retained earnings|^accumulated deficit|^saldo laba|^gewinnr[uü]cklagen|^未分配利润"),
    ("AdditionalPaidInCapital", "BS", r"^additional paid.in capital|^tambahan modal disetor|^kapitalr[uü]cklage|^资本公积"),
    ("TotalEquity", "BS", r"^total (stockholders|shareholders).? equity|^total equity|^jumlah ekuitas|^eigenkapital|^所有者权益合计|^股东权益合计"),
    ("TotalLiabilitiesAndEquity", "BS", r"^total liabilities and (stockholders|shareholders)?.? ?equity|^jumlah liabilitas dan ekuitas|^bilanzsumme passiva|^负债和所有者权益总计"),
    # ---- cash flow
    ("NetCashOperating", "CF", r"net cash.*operating activities|^arus kas.*(operasi|usaha)|^kas neto.*operasi|^mittelzufluss.*laufender|^经营活动.*现金流量净额"),
    ("NetCashInvesting", "CF", r"net cash.*investing activities|^arus kas.*investasi|^kas neto.*investasi|^投资活动.*现金流量净额"),
    ("NetCashFinancing", "CF", r"net cash.*financing activities|^arus kas.*pendanaan|^kas neto.*pendanaan|^筹资活动.*现金流量净额"),
    ("CapitalExpenditures", "CF", r"^purchases? of property|^capital expenditures?|^perolehan aset tetap|^acquisition of fixed assets|^购建固定资产"),
    ("DepreciationAmortization", "CF", r"^depreciation|^amortization|^penyusutan|^abschreibungen"),
    ("StockBasedCompensation", "CF", r"^stock.based compensation|^share.based|^beban kompensasi berbasis saham"),
    ("NetChangeInCash", "CF", r"^net (increase|decrease|change).*(in )?cash|^kenaikan \(penurunan\) neto kas|^penurunan neto kas|^kenaikan neto kas"),
    ("CashBeginning", "CF", r"cash.*beginning of (the )?(period|year)|^kas.*awal (tahun|periode)"),
    ("CashEnding", "CF", r"cash.*end of (the )?(period|year)|^kas.*akhir (tahun|periode)"),
    ("DividendsPaid", "CF", r"^(cash )?dividends? paid|^pembayaran dividen"),
    # ---- more balance-sheet lines (English / Bahasa Indonesia / German / Spanish)
    ("RestrictedCash", "BS", r"^restricted cash|^kas yang dibatasi|^eingeschr[aä]nkt verf"),
    ("OtherReceivables", "BS", r"^other receivables|^piutang lain|^sonstige forderungen|^otras cuentas por cobrar"),
    ("PrepaidExpenses", "BS", r"^prepaid|^pajak dibayar di muka|^biaya dibayar di muka|^uang muka|^gastos pagados|^rechnungsabgrenzung"),
    ("InvestmentsInAssociates", "BS", r"^investments? in (associates|joint ventures)|^investasi pada entitas|^penyertaan|^beteiligungen"),
    ("DeferredTaxAssets", "BS", r"^deferred tax assets?|^aset pajak tangguhan|^latente steueranspr"),
    ("ShortTermDebt", "BS", r"^short.term (debt|borrowings|loans)|^pinjaman jangka pendek|^kurzfristige (finanz)?verbindlichkeiten"),
    ("TaxesPayable", "BS", r"^(income )?taxes payable|^utang pajak|^steuerverbindlichkeiten"),
    ("AccruedLiabilities", "BS", r"^accrued (expenses|liabilities)|^beban akrual|^rückstellungen|^pasivos acumulados"),
    ("OtherPayables", "BS", r"^other payables|^utang lain|^sonstige verbindlichkeiten"),
    ("DeferredRevenue", "BS", r"^(deferred|unearned) (revenues?|income)|^pendapatan tangguhan|^ingresos diferidos|^passive rechnungsabgrenzung"),
    ("LeaseLiabilities", "BS", r"^(finance |operating )?lease liabilit|^utang sewa|^liabilitas sewa|^leasingverbindlichkeiten"),
    ("EmployeeBenefitLiabilities", "BS", r"^employee benefit|^liabilitas imbalan kerja|^pensionsr[uü]ckstellungen|^retirement benefit"),
    ("BondsPayable", "BS", r"^(bonds|notes|debentures) payable|^utang obligasi|^anleihen"),
    ("DecommissioningProvision", "BS", r"^provision for (decommissioning|restoration|asset retirement)|^provisi pembongkaran"),
    ("DeferredTaxLiabilities", "BS", r"^deferred tax liabilit|^liabilitas pajak tangguhan|^latente steuerverbindlichkeiten"),
    ("ShareCapital", "BS", r"^(share|issued and paid.up|common stock)( capital)?$|^modal saham|^gezeichnetes kapital|^capital social"),
    ("NonControllingInterest", "BS", r"^non.?controlling interests?|^kepentingan non ?pengendali|^anteile.*nicht beherrschender|^minority interests?"),
    # ---- more income-statement lines
    ("SellingAndMarketingExpense", "IS", r"^selling and marketing|^beban penjualan dan pemasaran|^vertriebskosten"),
    ("GeneralAdministrativeExpense", "IS", r"^general and administrative|^beban umum dan administrasi|^verwaltungskosten"),
    ("ForeignExchangeGainLoss", "IS", r"foreign (exchange|currency)|selisih kurs|wechselkurs"),
    ("ShareOfAssociatesProfit", "IS", r"^share (in|of) (the )?(net )?(profit|income|results|loss).*(associates|joint)|^bagian (atas )?laba.*(asosiasi|ventura)|^ergebnis aus.*beteiligung"),
    ("OtherIncomeExpense", "IS", r"^other (income|expenses?|\(expense\)|operating (income|expenses?))|^(pendapatan|beban) lain|^sonstige (erträge|aufwendungen)"),
    # ---- more cash-flow lines
    ("ProceedsFromBorrowings", "CF", r"^proceeds from.*(loans|borrowings|debt|bonds|notes)|^penerimaan dari (pinjaman|penerbitan obligasi)|^aufnahme"),
    ("RepaymentOfBorrowings", "CF", r"^(repayments?|payments?) of.*(loans|borrowings|debt|bonds|notes)|^pembayaran (pinjaman|obligasi)|^pelunasan|^tilgung"),
    ("InterestPaid", "CF", r"^(payments? of|cash paid for) (interest|finance costs)|^interest paid|^pembayaran (bunga|beban keuangan)|^gezahlte zinsen"),
    ("IncomeTaxPaid", "CF", r"^(payments? of|cash paid for) (corporate )?income tax|^income taxes? paid|^pembayaran pajak penghasilan|^gezahlte steuern"),
    ("ProceedsFromAssetSales", "CF", r"^proceeds from (the )?(sale|disposal) of|^hasil (dari )?penjualan aset|^hasil dari pelepasan"),
]
_C += i18n.CONCEPTS
_RX = [(c, st, re.compile(rx, re.I)) for c, st, rx in _C]
TOTAL_CONCEPTS = {"TotalAssets", "TotalLiabilities", "TotalEquity", "TotalLiabilitiesAndEquity", "TotalCurrentAssets", "TotalCurrentLiabilities", "GrossProfit",
                  "OperatingIncome", "NetIncome", "IncomeBeforeTax", "NetCashOperating", "NetCashInvesting", "NetCashFinancing", "NetChangeInCash", "TotalOperatingExpenses",
                  "TotalComprehensiveIncome"}


def norm(label):
    """Lower-case, drop footnote marks '(1)', '*', punctuation noise; keep letters, digits, CJK, apostrophes."""
    s = re.sub(r"\(\s*\d+\s*\)|\[\d+\]|[*†‡]", " ", unicodedata.normalize("NFKC", i18n.strip_note_marks(label or "")))
    s = re.sub(r"\s*[/|]\s*", " / ", s).lower()
    s = re.sub(r"[^\w\s.,'’()\-一-鿿\u0e00-\u0e7f\u0600-\u06ff/]", " ", s)
    return re.sub(r"\s+", " ", s).strip(" .,:;-")


def bilingual_parts(label):
    """'Pendapatan / Revenue' -> ['pendapatan', 'revenue']  (bilingual reports print both, separated by '/')."""
    parts = [norm(p) for p in re.split(r"\s+/\s+|\s*/\s+(?=[A-Za-z])", label or "") if norm(p)]
    return parts or [norm(label)]


def match(label, statement=None, path=None):
    """Concept id for a row label, trying every part of a bilingual label; None when unknown."""
    code = STATEMENT_CODE.get(statement)
    context = norm(" ".join(path or []))
    for part in bilingual_parts(label):
        if part in ("basic", "diluted") and re.search(r"per (common )?share|per saham|ergebnis je aktie", context):
            return "EPSBasic" if part == "basic" else "EPSDiluted"
        for concept, st, rx in _RX:
            if rx.search(part) and (st is None or code is None or st == code or (st == "IS" and code == "CI")):
                return concept
    return None


def statement_code(statement):
    """Short code for a statement type (e.g. BS, CF), if known."""
    return STATEMENT_CODE.get(statement)
