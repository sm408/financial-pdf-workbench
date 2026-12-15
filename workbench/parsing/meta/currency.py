"""Detect reporting currencies and the unit scale (thousands, millions)."""

import re
from collections import Counter

from workbench.finance import i18n


# ----------------------------------------------------------------------------- currencies & scale
ISO = ["USD", "EUR", "GBP", "INR", "JPY", "CNY", "RMB", "CHF", "CAD", "AUD", "SGD", "HKD", "KRW", "BRL", "MXN", "SEK", "NOK", "DKK",
       "ZAR", "AED", "SAR", "RUB", "TRY", "PLN", "NZD", "THB", "IDR", "MYR", "PHP", "VND", "CZK", "HUF", "ILS", "TWD", "EGP", "NGN", "KES", "QAR"]
SYMBOLS = [(r"R\$", "BRL"), (r"HK\$", "HKD"), (r"NZ\$", "NZD"), (r"A\$|AU\$", "AUD"), (r"C\$|CA\$", "CAD"), (r"S\$|SG\$", "SGD"), (r"US\$|U\.S\.\s?\$", "USD"),
           (r"€", "EUR"), (r"£", "GBP"), (r"₹|\bRs\.?(?=\s?\d|\s+in\b)|\bINR\b", "INR"), (r"₩", "KRW"), (r"₽", "RUB"), (r"₺", "TRY"), (r"₪", "ILS"),
           (r"人民币|\bRMB\b|\bCNY\b|renminbi|\byuan\b", "CNY"), (r"円|\byen\b", "JPY"), (r"CHF|Swiss francs?", "CHF")]
WORDS = [(r"U\.?S\.? dollars?|United States dollars?", "USD"), (r"\beuros?\b|\bEuro\b", "EUR"), (r"pounds? sterling|British pounds?", "GBP"),
         (r"Indian rupees?|crores?|lakhs?", "INR"), (r"Canadian dollars?", "CAD"), (r"Australian dollars?", "AUD"), (r"Singapore dollars?", "SGD"),
         (r"Japanese yen", "JPY"), (r"Swiss francs?", "CHF"), (r"美元", "USD"), (r"欧元", "EUR"), (r"港元|港币", "HKD"), (r"日元", "JPY")]
SCALE_PAT = [
    (r"in\s+(thousands|millions|billions|trillions)\b", None), (r"\bin\s+(000s|000'?s|'?000s?)\b", "thousands"), (r"\(\s*[$€£¥₹]?\s*000\s*\)", "thousands"),
    (r"in\s+(crores?|lakhs?|lacs?)\b", None), (r"\b(Mio\.?|Millionen|Mrd\.?|Milliarden|Tausend|TEUR|TCHF|TUSD|T€|Mio)\b", "de"),
    (r"en\s+(milliers|millions|milliards)\b", "fr"), (r"en\s+(miles|millones)\s+de\b", "es"), (r"(?:单位|單位)[:：]?\s*(万元|百万元|千元|亿元|元|百萬元|萬元|億元)", "zh"),
    (r"\b(\d{1,3}(?:[,.]\d{3})*)\s+(?:Mio|million)s?\b", None),
]
MULT = {"thousands": 1e3, "millions": 1e6, "billions": 1e9, "trillions": 1e12, "crore": 1e7, "lakh": 1e5}
DE_FR_ES = {"tausend": "thousands", "teur": "thousands", "tchf": "thousands", "tusd": "thousands", "t€": "thousands", "mio": "millions", "mio.": "millions",
            "millionen": "millions", "mrd": "billions", "mrd.": "billions", "milliarden": "billions", "milliers": "thousands", "millions": "millions",
            "milliards": "billions", "miles": "thousands", "millones": "millions", "万元": "ten-thousands", "百万元": "millions", "百萬元": "millions",
            "千元": "thousands", "亿元": "hundred-millions", "億元": "hundred-millions", "萬元": "ten-thousands", "元": "units"}
MULT.update({"ten-thousands": 1e4, "hundred-millions": 1e8, "units": 1})


def detect_currencies(text):
    """Detect reporting currencies with a count and sample evidence."""
    c = Counter(); ev = {}
    def add(code, m):
        c[code] += 1
        ev.setdefault(code, text[max(0, m.start() - 30):m.end() + 30].replace("\n", " "))
    for code in ISO:
        for m in re.finditer(rf"\b{code}\b", text):
            add("CNY" if code == "RMB" else code, m)
    for pat, code in SYMBOLS + WORDS + i18n.CURRENCY_WORDS:
        for m in re.finditer(pat, text, re.I if pat[0].isalpha() or pat.startswith("(?") else 0):
            add(code, m)
    dollars = len(re.findall(r"(?<![A-Za-z$])\$\s?\(?\d", text))
    if dollars:
        c["USD"] += dollars  # a bare "$" is most often US dollars unless another dollar currency is named
        ev.setdefault("USD", "bare $ sign (assumed US dollars)")
    yen = len(re.findall(r"¥\s?\d", text))
    if yen:
        code = "CNY" if c["CNY"] and not c["JPY"] else "JPY"
        c[code] += yen; ev.setdefault(code, "¥ sign")
    if "INR" in c and "crore" in text.lower():
        c["INR"] += 2
    total = sum(c.values()) or 1
    rep = None
    m = re.search(r"(?:reporting|presentation|functional)\s+currency[^.\n]{0,80}", text, re.I) or re.search(
        r"(?:presented|expressed|reported|stated)\s+in\s+([^.\n]{0,40}(?:dollars?|euros?|pounds?|rupees?|yen|yuan|renminbi|francs?)|[A-Z]{3})", text, re.I)
    if m:
        sub = detect_currencies_simple(m.group(0))
        rep = sub[0] if sub else None
    return {"reporting": rep or (c.most_common(1)[0][0] if c else None),
            "reporting_basis": "stated in document" if rep else ("most frequent" if c else None),
            "detected": [{"code": k, "count": v, "share": round(v / total, 2), "evidence": ev.get(k, "")} for k, v in c.most_common(6)]}


def detect_currencies_simple(s):
    """Currency codes mentioned in a string."""
    out = []
    for code in ISO:
        if re.search(rf"\b{code}\b", s):
            out.append("CNY" if code == "RMB" else code)
    for pat, code in SYMBOLS + WORDS:
        if re.search(pat, s, re.I) and code not in out:
            out.append(code)
    return out


def detect_scale(text):
    """Detect the unit scale (thousands, millions, ...) from text."""
    c, ev = Counter(), {}
    for pat, kind in SCALE_PAT:
        for m in re.finditer(pat, text, re.I):
            g = m.group(1) if m.groups() else m.group(0)
            if kind in (None,) and m.re.pattern.startswith(r"\b(\d"):
                continue
            key = kind if kind in MULT else (g.lower().rstrip("s") if g.lower().rstrip("s") in ("crore", "lakh", "lac") else g.lower())
            key = {"lac": "lakh"}.get(key, key)
            key = DE_FR_ES.get(key, key if key in MULT else DE_FR_ES.get(key + "s", key))
            if key in MULT:
                c[key] += 1; ev.setdefault(key, text[max(0, m.start() - 25):m.end() + 25].replace("\n", " "))
    for key, m in i18n.find_scales(text):
        c[key] += 1; ev.setdefault(key, m.group(0))
    per_share = bool(re.search(r"except\s+(?:for\s+)?per[\s-]share|per share (?:data|amounts)", text, re.I))
    if not c:
        return {"primary": "units", "multiplier": 1, "basis": "no scale statement found — assuming whole units", "detected": [], "per_share_in_units": per_share}
    return {"primary": c.most_common(1)[0][0], "multiplier": MULT[c.most_common(1)[0][0]], "basis": "stated in document",
            "detected": [{"unit": k, "multiplier": MULT[k], "count": v, "evidence": ev[k]} for k, v in c.most_common()], "per_share_in_units": per_share}
