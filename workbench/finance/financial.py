"""Financial-statement layer: classify tables, read units/periods, normalise figures to numbers.

Multilingual: statement titles and scale phrases are recognised in English, German, French, Spanish, Italian,
Portuguese, Dutch and Chinese; numbers accept US (1,234.56), European (1.234,56), Swiss (1'234.56) and
space-grouped (1 234,56) formats.
"""
import re

from workbench.parsing import meta as _meta

CUR_SYMBOLS = {"$": "USD", "€": "EUR", "£": "GBP", "¥": "JPY", "₹": "INR"}
DASHES = {"—", "–", "-", "— —"}
YEAR = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")
EU_LANGS = {"de", "fr", "es", "it", "pt", "nl", "sv", "pl", "tr", "id", "ru"}

# statement keywords per type, in several languages (matched against the table's title, lower-cased)
TITLES = [
    ("cash_flow", r"cash flows?|kapitalflussrechnung|geldflussrechnung|flux de trésorerie|flujos? de efectivo|rendiconto finanziario|fluxos? de caixa|"
                  r"kasstroomoverzicht|现金流量表|現金流量表"),
    ("balance_sheet", r"balance sheets?|financial position|bilanz|vermögensrechnung|bilan\b|situation financière|estado de situación|balance de situación|"
                      r"stato patrimoniale|balanço patrimonial|balans\b|资产负债表|資產負債表"),
    ("equity_statement", r"changes in (?:stockholders|shareholders|total)? ?equity|statements? of (?:redeemable )?.{0,60}equity|eigenkapitalveränderungsrechnung|"
                         r"variation des capitaux propres|cambios en el patrimonio|variazioni del patrimonio|mutações do patrimônio|"
                         r"mutatieoverzicht eigen vermogen|所有者权益变动表|股东权益变动表|權益變動表"),
    ("comprehensive_income", r"comprehensive (?:income|loss)|gesamtergebnisrechnung|résultat global|resultado global|conto economico complessivo|综合收益表|綜合收益表"),
    ("income_statement", r"statements? of (?:consolidated )?(?:operations|income|earnings|profit)|income statements?|profit (?:and|&) loss|gewinn- und verlustrechnung|ergebnisrechnung|"
                         r"compte de résultat|cuenta de (?:resultados|pérdidas)|estado de resultados|conto economico|demonstração do resultado|"
                         r"winst-en-verliesrekening|利润表|利潤表|损益表|損益表"),
]
LABEL_HINTS = [
    ("balance_sheet", r"total assets|total liabilities|summe aktiva|bilanzsumme|total de l.actif|total del activo|totale attivo"),
    ("cash_flow", r"net cash (?:provided|used)|cash flows? from|mittelzufluss|flux net de trésorerie|flujos de efectivo"),
    ("equity_statement", r"balance as of|balance at|stand zum|solde au|saldo a"),
    ("income_statement", r"net income|gross profit|operating income|revenues?\b|umsatzerlöse|chiffre d.affaires|ingresos|ricavi|净利润|营业收入"),
]


def _amount(core, eu):
    """'1,234.56' / '1.234,56' / "1'234" / '1 234,5' -> float. `eu`: '.' groups thousands and ',' is the decimal mark."""
    core = re.sub(r"[\s  '’]", "", core)
    if "," in core and "." in core:
        dec = "," if core.rfind(",") > core.rfind(".") else "."
        thou = "." if dec == "," else ","
        return float(core.replace(thou, "").replace(dec, "."))
    if "," in core:
        if eu:
            return float(core.replace(",", "."))
        return float(core.replace(",", "")) if re.fullmatch(r"\d{1,3}(,\d{3})+", core) else float(core.replace(",", "."))
    if core.count(".") > 1 or (eu and re.fullmatch(r"\d{1,3}\.\d{3}", core)):
        return float(core.replace(".", ""))
    return float(core)


def to_number(s, eu=False):
    """'(670)' -> -670.0, '—' -> 0.0, '35,209' -> 35209.0, '12.5%' -> 12.5; '' / text -> None."""
    s = (s or "").strip()
    if not s:
        return None
    if s in DASHES:
        return 0.0
    if not re.fullmatch(r"[\s(\-–−$€£¥₹]*[\d.,\s  '’]+\s*[)%]*", s):
        return None
    neg = s.startswith(("(", "-", "–", "−")) or s.endswith(")")
    core = re.sub(r"[^\d.,\s  '’]", "", s).strip()
    if not re.search(r"\d", core):
        return None
    try:
        v = _amount(core, eu)
    except ValueError:
        return None
    return -v if neg else v


def statement_type(title, labels):
    """Classify a table as a statement type from its title and row labels."""
    t = title.lower()
    for kind, pat in TITLES:
        if re.search(pat, t):
            if kind == "comprehensive_income" and re.search(r"profit or loss|laba rugi|income statement|statements? of (?:operations|income)|profit (?:and|&) loss", t):
                return "income_statement"       # "statement of profit or loss AND other comprehensive income" is one combined income statement
            return kind
    if len(labels) < 12:        # a handful of rows that merely mention "revenue" is a note or MD&A table, not a primary statement
        return "table"
    ls = " ".join(labels).lower()
    for kind, pat in LABEL_HINTS:
        if re.search(pat, ls):
            return kind
    return "table"


def values(body, eu=False):
    """Parse the value cells of table rows into numbers."""
    data = []
    for r in body:
        vals = [to_number(c, eu) for c in r[1:]]
        kind = "section" if not any(v is not None for v in vals) and not any(r[1:]) else "line"
        data.append({"label": r[0], "values": vals, "kind": kind,
                     "total": bool(re.match(r"\s*(total\b|summe\b|gesamt|net (income|loss|cash)|totale?\b|总计|合计)", r[0], re.I))})
    return data


def enrich(rows, context, locale=None):
    """rows: [header, *body] with body rows = [label, v1..vn]. context: text found above the table."""
    header, body = rows[0], rows[1:]
    sc = _meta.detect_scale(context)
    unit = sc["primary"] if sc["detected"] else None
    note = re.search(r"\(([^)]{0,80}(?:\bin\b|\ben\b|Mio|单位|單位)[^)]{0,60})\)", context, re.I)
    symbols = {c for r in rows for cell in r for c in cell if c in CUR_SYMBOLS}
    cur = _meta.detect_currencies(context)["reporting"] if context.strip() else None
    title = ""
    for line in reversed([l.strip() for l in context.split("\n") if l.strip()]):
        if len(line) < 120 and not line.startswith("(") and any(re.search(p, line.lower()) for _, p in TITLES):
            title = line
            break
    labels = [r[0] for r in body]
    columns = []
    for j in range(1, len(header)):
        label = header[j]
        years = [m.group(0) for m in YEAR.finditer(label)]
        columns.append({"label": label, "year": int(years[-1]) if years else None})
    return {
        "title": title,
        "statement_type": statement_type(title, labels),
        "units": unit,
        "multiplier": sc["multiplier"] if unit else 1,
        "units_note": note.group(1) if note else None,
        "currency": cur or (CUR_SYMBOLS[sorted(symbols)[0]] if symbols else None),
        "columns": columns,
        "data": values(body, locale in EU_LANGS),
    }


def renumber(block, locale):
    """Re-read a table's figures with the document's locale (known only once the language is detected)."""
    if block.get("meta"):
        block["meta"]["data"] = values(block["rows"][1:], locale in EU_LANGS)
