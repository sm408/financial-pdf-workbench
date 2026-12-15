"""Detect reporting periods (fiscal year, interim) from document text."""

import re
from collections import Counter

from workbench.finance import i18n


# ----------------------------------------------------------------------------- periods
MONTHS = ("January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec|"
          "Januar|Februar|März|Mai|Juni|Juli|Oktober|Dezember|janvier|février|mars|avril|juin|juillet|août|septembre|octobre|novembre|décembre|"
          "enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre|gennaio|febbraio|aprile|maggio|giugno|luglio|settembre|"
          "ottobre|dicembre|janeiro|fevereiro|março|junho|julho|setembro|outubro|dezembro")
DATE = rf"(?:(?:{MONTHS})\.?\s+\d{{1,2}},?\s+(?:19|20)\d{{2}}|\d{{1,2}}(?:st|nd|rd|th)?\.?\s+(?:de\s+)?(?:{MONTHS})\.?,?\s+(?:de\s+)?(?:19|20)\d{{2}}|(?:19|20)\d{{2}}-\d{{2}}-\d{{2}}|\d{{1,2}}/\d{{1,2}}/(?:19|20)\d{{2}}|\d{{1,2}}\.\d{{1,2}}\.(?:19|20)\d{{2}}|(?:19|20)\d{{2}}年\d{{1,2}}月\d{{1,2}}日)"
LOCAL_END = re.compile(rf"(?:Geschäftsjahr|Stichtag|zum|exercice(?:\s+clos)?|clos\s+le|au|ejercicio(?:\s+terminado)?|terminado\s+el|esercizio(?:\s+chiuso)?|chiuso\s+al|截至|年度)\s*[:：]?\s*({DATE})", re.I)
PERIOD_RE = re.compile(rf"(fiscal\s+year|financial\s+year|year|years|twelve\s+months|12\s+months|quarterly\s+period|quarter|three\s+months|six\s+months|nine\s+months|period)\s+ended\s+({DATE})|(as\s+of|as\s+at)\s+({DATE})", re.I)


def detect_periods(text, table_years):
    """Detect period end dates, kinds and fiscal years from text and table headers."""
    ends, kinds = Counter(), Counter()
    for m in PERIOD_RE.finditer(text):
        if m.group(1):
            k = m.group(1).lower()
            kind = "annual" if re.search(r"year|twelve|12", k) else "quarterly" if re.search(r"quarter|three", k) else "half-year" if "six" in k else "nine-month" if "nine" in k else "period"
            kinds[kind] += 1
            ends[re.sub(r"\s+", " ", m.group(2))] += 1
        else:
            ends[re.sub(r"\s+", " ", m.group(4))] += 0.5
    for m in LOCAL_END.finditer(text):
        ends[re.sub(r"\s+", " ", m.group(1))] += 1
        kinds["annual"] += 1 if re.search(r"Geschäftsjahr|exercice|ejercicio|esercizio|年度", m.group(0), re.I) else 0
    yrs = Counter()
    for y in table_years:
        yrs[y] += 3
    for m in re.finditer(r"\b(?:FY|fiscal(?:\s+year)?\s*|financial year\s*)'?((?:19|20)?\d{2})\b", text, re.I):
        y = int(m.group(1)); y = y + 2000 if y < 100 else y
        yrs[y] += 2
    for m in re.finditer(DATE, text):
        y = int(re.search(r"(?:19|20)\d{2}", m.group(0)).group(0)); yrs[y] += 1
    for m in re.finditer(r"\b(?:Annual Report|Geschäftsbericht|Rapport annuel|Informe anual|年度报告|年报)\s+((?:19|20)\d{2})", text, re.I):
        yrs[int(m.group(1))] += 3
    import datetime
    maxy = datetime.date.today().year + 1
    years = sorted({y for y, n in yrs.items() if 1990 <= y <= maxy and n >= 2}, reverse=True)
    primary_end = ends.most_common(1)[0][0] if ends else None
    stated = i18n.period_end(text)                  # 自 2026年4月1日 至 2026年9月30日
    if stated and (not primary_end or re.search(r"年|-", primary_end)):
        primary_end = stated.isoformat()
    py = int(re.search(r"(?:19|20)\d{2}", primary_end).group(0)) if primary_end else (years[0] if years else None)
    if py:
        years = [y for y in years if py - 6 <= y <= py + 1]      # citations and legal references (1997, 2003 …) are not reporting periods
    mo = re.search(MONTHS, primary_end or "", re.I)
    ptype = kinds.most_common(1)[0][0] if kinds else None
    return {"type": ptype, "period_end": primary_end, "fiscal_year": py, "fiscal_year_end_month": mo.group(0).title() if mo else None,
            "years": years, "span": f"{years[-1]}–{years[0]}" if len(years) > 1 else (str(years[0]) if years else None),
            "period_ends_seen": [{"date": d, "count": n} for d, n in ends.most_common(5)],
            "years_evidence": {"table_columns": sorted(set(table_years), reverse=True)}}
