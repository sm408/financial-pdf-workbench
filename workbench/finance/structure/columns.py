"""Column-header parsing: periods, period types, measures and locale detection."""

import datetime
import re
from workbench.finance import concepts
from workbench.finance import financial
from workbench.finance import i18n


MONTH = {}
for _i, _names in enumerate([
        "january januari januar janvier enero jan", "february februari februar février febrero feb", "march maret märz mars marzo mar", "april avril abril apr",
        "may mei mai mayo", "june juni juin junio jun", "july juli juillet julio jul", "august agustus août agosto aug", "september septembre septiembre sep sept",
        "october oktober octobre octubre okt oct", "november nov novembre noviembre", "december desember dezember décembre diciembre des dec"], 1):
    for _n in _names.split():
        MONTH[_n] = _i
for _n, _i in i18n.MONTHS.items():
    MONTH.setdefault(_n, _i)
YEAR_RX = re.compile(r"(?<!\d)((?:19|20)\d{2})(?!\d)")
DURATION = [("FY", r"year ended|years ended|fiscal year|twelve months|12 months|annual|tahun yang berakhir|tahun buku|jahr|exercice|ejercicio|年度"),
            ("Q", r"three months|quarter|\bq[1-4]\b|kuartal|triwulan|trimestre"), ("H", r"six months|half[- ]year|semester|halbjahr|6 months"),
            ("9M", r"nine months|9 months|year to date|\bytd\b")]


def slug(text, n=40):
    """URL-safe slug of a title, max n characters."""
    s = re.sub(r"[^a-z0-9]+", "-", concepts.norm(text).lower()).strip("-")
    return s[:n].strip("-") or "table"


def parse_date(text):
    """First full date in `text` -> datetime.date, understanding English/Indonesian/German/French/Spanish month names."""
    t = text or ""
    found = i18n.dates_in(t)
    if found:                              # "自 2026年4月1日 至 2026年9月30日": a range is named by its end
        return max(found) if re.search(r"至|부터|[~〜～]", t) else found[0]
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", t)
    if m:
        return _mk(m[1], m[2], m[3])
    m = re.search(r"(\d{4})年\s*(\d{1,2})月\s*(\d{1,2})日", t)
    if m:
        return _mk(m[1], m[2], m[3])
    m = re.search(r"(?<!\d)(\d{1,2})\.(\d{1,2})\.(\d{4})", t)
    if m:
        return _mk(m[3], m[2], m[1])
    m = re.search(r"([^\W\d_]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})", t)
    if m and m[1].lower() in MONTH:
        return _mk(m[3], MONTH[m[1].lower()], m[2])
    m = re.search(r"(\d{1,2})(?:st|nd|rd|th)?\.?\s+(?:de\s+)?([^\W\d_]+)\.?,?\s+(?:de\s+)?(\d{4})", t)
    if m and m[2].lower() in MONTH:
        return _mk(m[3], MONTH[m[2].lower()], m[1])
    return None


def _mk(y, mo, d):
    try:
        return datetime.date(int(y), int(mo), int(d))
    except ValueError:
        return None


def table_locale(rows, doc_lang):
    """True when the table prints 1.234,5 (dot = thousands). Decided from the figures themselves, else from the document language."""
    dots = commas = 0
    for r in rows[1:]:
        for c in r[1:]:
            if re.search(r"\d\.\d{3}(?!\d)", c) and not re.search(r",\d{3}(?!\d)", c):
                dots += 1
            if re.search(r"\d,\d{3}(?!\d)", c) and not re.search(r"\.\d{3}(?!\d)", c):
                commas += 1
    if dots >= 2 and dots > commas * 1.5:
        return True
    if commas >= 2 and commas > dots * 1.5:
        return False
    return doc_lang in financial.EU_LANGS


BOILER = re.compile(r"subsidiar|entitas anak|statements? of |consolidated|konsolidasi|\((?:continued|lanjutan|cont\.?)\)|expressed in|unless otherwise|dinyatakan|kecuali|"
                    r"financial position|posisi keuangan|^as (?:of|at)$", re.I)
CONT_RX = re.compile(r"\(\s*(?:continued|cont\.?|lanjutan|fortsetzung|suite)\s*\)", re.I)
NOTES_RX = re.compile(r"catatan|\bnotes?\b|anmerk|\bnota\b|附注", re.I)


def clean_pieces(pieces):
    """Drop the page's title block (company, statement title, units line) that the header search swept into a column header: keep what follows
    the last boilerplate line."""
    pieces = [p for p in (pieces or []) if p and p.strip()]
    last = max((i for i, p in enumerate(pieces) if BOILER.search(p)), default=-1)
    return pieces[last + 1:] if last >= 0 else pieces


def _shared_prefix(cols):
    """A parent phrase printed once above several period columns ('For the Year Ended December 31,') belongs to all of them."""
    per = [c for c in cols if c.get("period") and c.get("header")]
    if len(per) < 2:
        return
    def head(c):
        h = c["header"]
        k = next((i for i, p in enumerate(h) if YEAR_RX.search(p)), len(h))
        return h[:k]
    best = max(per, key=lambda c: len(head(c)))
    pre = head(best)
    if not pre or any(YEAR_RX.search(p) for p in pre):
        return
    for c in per:
        if c is not best and not head(c) and not any(NOTES_RX.search(p) for p in c["header"]):
            c["header"] = pre + c["header"]


def parse_column(header, pieces, statement, fye):
    """Column header -> dimensions: period (key/end/type), measure (value | change | pct | attr)."""
    h = (header or "").strip()
    low = h.lower()
    years = YEAR_RX.findall(h)
    col = {"header": pieces or ([h] if h else []), "label": h}
    if re.search(r"\bvs\.?\b|versus|change|variance|perubahan|veränderung|variation", low) and len(set(years)) >= 2:
        pct = bool(re.search(r"%|percent|persen|pct", h))
        col.update(key=f"{years[0]}-vs-{years[1]}:{'pct' if pct else 'abs'}", measure="pct" if pct else "change", period=None, period_type="change")
        return col
    d = parse_date(h)
    if not d and years:
        y = int(years[-1])
        m, dd = (fye.month, fye.day) if fye else (12, 31)
        d = _mk(y, m, min(dd, 28 if m == 2 else dd)) or _mk(y, 12, 31)
    if not d:
        if NOTES_RX.search(h) and len(h) < 40:
            col.update(key="attr:notes", measure="attr", period=None, period_type=None)
        elif statement == "equity_statement" and h:         # equity statements: columns are components of equity, rows are movements
            col.update(key="c:" + slug(h, 60), measure="component", period=None, period_type=None)
        else:
            col.update(key="attr:" + slug(h or "col"), measure="attr", period=None, period_type=None)
        return col
    ptype = next((t for t, rx in i18n.DURATION if re.search(rx, low)), None) or next((t for t, rx in DURATION if re.search(rx, low)), None)
    if statement == "balance_sheet" and i18n.dates_in(h) and not re.search(r"至|부터|[~〜～]", h):
        ptype = "instant"                  # 前連結会計年度 (2026年3月31日): the year is named, but the column is that day's balance
    if not ptype:
        ptype = "instant" if statement == "balance_sheet" or re.search(r"as of|as at|pada tanggal|per \d|stand", low) else "FY"
    if ptype == "instant":
        key = d.isoformat()
    elif ptype == "FY":
        key = f"FY{d.year}" if (not fye or d.month == fye.month) else f"FY{d.year}@{d.isoformat()}"
    elif ptype == "Q":
        key = f"Q{(d.month - 1) // 3 + 1}-{d.year}"
    elif ptype == "H":
        first_half = d.month <= 6 or re.search(r"中間|期中|半期|반기|中期|上半年|半年度", h)      # an interim period is the first half of the fiscal year
        key = f"H{1 if first_half else 2}-{d.year}"
    else:
        key = f"9M-{d.year}"
    col.update(key=key, measure="value", period=d.isoformat(), period_type=ptype)
    return col
