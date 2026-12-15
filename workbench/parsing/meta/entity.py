"""Detect the reporting entity, its identifiers and the document type."""

import re

from workbench.finance.i18n import DOCTYPES as I18N_DOCTYPES
from collections import Counter


# ----------------------------------------------------------------------------- entity & identifiers
SUFFIX = (r"Inc\.?|Incorporated|Corporation|Corp\.?|Company|Co\.|Ltd\.?|Limited|LLC|L\.L\.C\.|LLP|L\.P\.|PLC|plc|GmbH|AG|SE|S\.A\.|SA|N\.V\.|NV|B\.V\.|BV|"
          r"AB|ASA|A/S|Oyj|S\.p\.A\.|SpA|Pty|Pvt\.?|Holdings?|Group|Bancorp|Bank|Trust|股份有限公司|有限公司|集团|株式会社")
NAME_RE = re.compile(rf"^((?:[A-Z0-9][\w&.,'’\-]*\s+){{0,6}}?(?:{SUFFIX}))(?:\s|$|[,;)])")
GENERIC = re.compile(r"^(the\s+)?(company|group|corporation|registrant|bank|trust|board)$", re.I)
EXACT = re.compile(r"exact name of registrant|nom de la société|firma|razón social|公司名称|注册人名称", re.I)


SUFFIX_EXTRA = r"\(Persero\)(?:\s+Tbk\.?)?|Persero|Tbk\.?"
LEGAL = re.compile(rf"\b((?:[A-Z][\w&.'’\-]*,?\s+){{0,4}}?(?:(?i:{SUFFIX_EXTRA})|{SUFFIX}))(?=[\s,;).:]|$)")


def detect_entity(lines, native, big_text, all_lines=None):
    """Detect the reporting entity's name from the first pages, with evidence."""
    all_lines = all_lines if all_lines is not None else lines
    cands = Counter(); why = {}
    for i, ln in enumerate(lines[:400]):
        if EXACT.search(ln):
            for j in range(i - 1, max(-1, i - 4), -1):
                prev = lines[j].strip(" ()*")
                if prev and not re.fullmatch(r"[\d\W]+", prev) and len(prev) < 90 and not re.search(r"form\s+10|annual report|securities and exchange|washington|commission file", prev, re.I):
                    cands[prev] += 6; why[prev] = "cover page: line above “exact name of registrant”"; break
    # legal-entity names anywhere in the document: a company named on every page beats one named in passing
    seen_in = Counter()
    for i, ln in enumerate(all_lines):
        ln = ln.strip()
        if not ln or len(ln) > 300:
            continue
        for m in LEGAL.finditer(ln):
            n = m.group(1).strip(" ,;.")
            if GENERIC.match(n) or len(n) < 5 or re.match(r"(?:The|Our|This|Such|Each|Any)\s", n):
                continue
            n = re.sub(r"[\s.,]+$", "", n)
            seen_in[n] += 1
            cands[n] += 0.6 + (2 if ln.strip(" ,.") == n else 0) + (1 if i < 60 else 0)  # standalone line = title / header
            why.setdefault(n, f"legal-entity name (seen {{}}×)")
    for n, c in seen_in.items():
        why[n] = f"legal-entity name with company suffix, seen {c}×"
        cands[n] = min(cands[n], 14)
    for n, b in big_text:
        cands[n] += 1.5; why.setdefault(n, "largest text on first page")
    if native.get("title") and len(native["title"]) < 80 and re.search(SUFFIX, native["title"]):
        cands[native["title"]] += 1.5; why.setdefault(native["title"], "PDF title property")
    if native.get("author") and re.search(SUFFIX, native["author"]):
        cands[native["author"]] += 1; why.setdefault(native["author"], "PDF author property")
    if not cands:
        return {"name": None, "confidence": 0, "candidates": []}
    # merge near duplicates (case / trailing punctuation) so counts add up
    merged = Counter()
    for n, s in cands.items():
        merged[re.sub(r"[\s.,]+$", "", n)] += s
    ranked = merged.most_common(5)
    top = ranked[0]
    conf = min(0.97, 0.35 + top[1] / 14)
    return {"name": top[0], "confidence": round(conf, 2), "basis": why.get(top[0], ""),
            "candidates": [{"name": n, "score": round(s, 1), "basis": why.get(n, "")} for n, s in ranked]}


def detect_identifiers(text):
    """Find CIK, ticker, ISIN and similar identifiers."""
    ids = {}
    def put(k, v):
        if v and k not in ids:
            ids[k] = v
    m = re.search(r"(?:Central Index Key|CIK)\D{0,15}(\d{6,10})", text, re.I); put("cik", m and m.group(1))
    m = re.search(r"Commission\s+(?:File|file)\s+(?:Number|No\.?)\D{0,6}(\d{1,3}-\d{3,6})", text, re.I); put("sec_file_number", m and m.group(1))
    m = re.search(r"Employer\s+Identification\s+(?:No\.?|Number)[^\d]{0,30}(\d{2}-\d{7})|(\d{2}-\d{7})\s*\n?\s*\(?I\.?R\.?S", text, re.I); put("ein", m and (m.group(1) or m.group(2)))
    m = re.search(r"\b([A-Z]{2}[A-Z0-9]{9}\d)\b(?=[^\n]{0,0})", text)
    if m and re.search(r"ISIN", text[max(0, m.start() - 40):m.start()], re.I):
        put("isin", m.group(1))
    m = re.search(r"\bLEI\b\D{0,12}([A-Z0-9]{18}\d{2})", text); put("lei", m and m.group(1))
    m = re.search(r"\b([LU]\d{5}[A-Z]{2}\d{4}[A-Z]{3}\d{6})\b", text); put("cin", m and m.group(1))
    m = re.search(r"\b([A-Z]{1,5})\s+(?:The\s+)?(?:Nasdaq|NASDAQ|New York Stock Exchange|NYSE)", text)
    if m and m.group(1) not in ("THE", "OF", "ON", "AND", "STOCK"):
        put("ticker", m.group(1)); put("exchange", "Nasdaq" if "asdaq" in m.group(0).lower() else "NYSE")
    else:
        m = re.search(r"(?:NASDAQ|NYSE|BSE|NSE|LSE|TSX|ASX|SGX|HKEX|Euronext|XETRA)\s*[:\-]\s*([A-Z0-9.]{1,8})", text); put("ticker", m and m.group(1))
    return ids


DOCTYPES = [(r"FORM\s+10-K\b|\b10-K\b", "Form 10-K (US annual report)"), (r"FORM\s+10-Q\b", "Form 10-Q (US quarterly report)"), (r"FORM\s+20-F\b", "Form 20-F (annual report, foreign issuer)"),
            (r"FORM\s+40-F\b", "Form 40-F"), (r"FORM\s+8-K\b", "Form 8-K (current report)"), (r"FORM\s+6-K\b", "Form 6-K"), (r"FORM\s+S-1\b|prospectus", "Registration statement / prospectus"),
            (r"half[-\s]year(?:ly)? (?:report|results)|interim (?:report|financial)", "Interim / half-year report"), (r"earnings (?:release|press release)|press release", "Earnings release"),
            (r"integrated report", "Integrated report"), (r"annual report(?: and accounts)?", "Annual report"), (r"Geschäftsbericht|Jahresabschluss", "Annual report (German)"),
            (r"rapport (?:annuel|financier)|document d.enregistrement universel", "Annual report (French)"), (r"informe anual|cuentas anuales", "Annual report (Spanish)"),
            (r"年度报告|年报|年度報告", "Annual report (Chinese)"), (r"quarterly report|quarterly results", "Quarterly report")]


def detect_doctype(head):
    """Detect the document type (10-K, annual report, ...) from the first page."""
    for pat, name in I18N_DOCTYPES + DOCTYPES:      # half-year first: 半年度报告 contains 年度报告
        if re.search(pat, head, re.I):
            return name
    return None
