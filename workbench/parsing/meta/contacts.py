"""Detect contact details and country from document text."""

import re
from collections import Counter


# ----------------------------------------------------------------------------- contacts & country
COUNTRIES = {"United States": "US", "USA": "US", "U.S.A.": "US", "United Kingdom": "GB", "UK": "GB", "England": "GB", "Scotland": "GB", "Canada": "CA", "India": "IN",
             "Germany": "DE", "Deutschland": "DE", "France": "FR", "Spain": "ES", "España": "ES", "Italy": "IT", "Italia": "IT", "Netherlands": "NL", "Nederland": "NL",
             "Switzerland": "CH", "Schweiz": "CH", "Suisse": "CH", "Ireland": "IE", "Singapore": "SG", "Hong Kong": "HK", "China": "CN", "Japan": "JP", "Australia": "AU",
             "Brazil": "BR", "Brasil": "BR", "Mexico": "MX", "México": "MX", "Sweden": "SE", "Norway": "NO", "Denmark": "DK", "Finland": "FI", "Belgium": "BE", "Austria": "AT",
             "Luxembourg": "LU", "Portugal": "PT", "Poland": "PL", "South Africa": "ZA", "United Arab Emirates": "AE", "UAE": "AE", "Saudi Arabia": "SA", "Israel": "IL",
             "South Korea": "KR", "Korea": "KR", "Taiwan": "TW", "Cayman Islands": "KY", "Bermuda": "BM", "Turkey": "TR", "Indonesia": "ID", "Malaysia": "MY", "Thailand": "TH",
             "Russia": "RU", "New Zealand": "NZ", "Argentina": "AR", "Chile": "CL", "Nigeria": "NG", "Kenya": "KE", "Egypt": "EG", "Greece": "GR", "Czech Republic": "CZ",
             "中国": "CN", "日本": "JP", "香港": "HK"}
ISO_NAME = {}
for _n, _c in COUNTRIES.items():
    ISO_NAME.setdefault(_c, _n if _n not in ("USA", "U.S.A.", "UK", "UAE", "Deutschland", "Italia", "Nederland", "Schweiz", "Suisse", "España", "Brasil", "México") else None)
ISO_NAME.update({"US": "United States", "GB": "United Kingdom", "DE": "Germany", "IT": "Italy", "NL": "Netherlands", "CH": "Switzerland", "ES": "Spain", "BR": "Brazil", "MX": "Mexico", "AE": "United Arab Emirates"})
US_STATES = ("Alabama Alaska Arizona Arkansas California Colorado Connecticut Delaware Florida Georgia Hawaii Idaho Illinois Indiana Iowa Kansas Kentucky Louisiana Maine "
             "Maryland Massachusetts Michigan Minnesota Mississippi Missouri Montana Nebraska Nevada Ohio Oklahoma Oregon Pennsylvania Tennessee Texas Utah Vermont "
             "Virginia Washington Wisconsin Wyoming").split() + ["New Hampshire", "New Jersey", "New Mexico", "New York", "North Carolina", "North Dakota", "Rhode Island",
                                                               "South Carolina", "South Dakota", "West Virginia", "District of Columbia"]
CA_PROV = ["Ontario", "Quebec", "Québec", "British Columbia", "Alberta", "Manitoba", "Saskatchewan", "Nova Scotia", "New Brunswick"]
PHONE_CC = {"1": "US/CA", "44": "GB", "49": "DE", "33": "FR", "34": "ES", "39": "IT", "31": "NL", "41": "CH", "353": "IE", "65": "SG", "852": "HK", "86": "CN", "81": "JP",
            "61": "AU", "91": "IN", "55": "BR", "52": "MX", "46": "SE", "47": "NO", "45": "DK", "358": "FI", "32": "BE", "43": "AT", "352": "LU", "351": "PT", "48": "PL",
            "27": "ZA", "971": "AE", "966": "SA", "972": "IL", "82": "KR", "886": "TW", "90": "TR", "62": "ID", "60": "MY", "66": "TH", "7": "RU", "64": "NZ"}
STREET = (r"Street|St\.?|Avenue|Ave\.?|Road|Rd\.?|Boulevard|Blvd\.?|Drive|Dr\.?|Way|Lane|Ln\.?|Parkway|Pkwy\.?|Place|Pl\.?|Court|Ct\.?|Plaza|Highway|Hwy\.?|Square|Floor|Suite|"
          r"Strasse|Straße|str\.|rue|Rue|avenue|boulevard|Calle|Avenida|Via|Viale|Piazza|Platz|Allee|Weg|Marg|Nagar|Tower|Building|Park")
POSTAL = (r"\b\d{5}(?:-\d{4})?\b|\b[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2}\b|\b[A-Z]\d[A-Z]\s?\d[A-Z]\d\b|\b\d{4}\s?[A-Z]{2}\b|\b\d{6}\b|\b\d{4}\b(?=\s+[A-Z][a-z])|〒\s?\d{3}-?\d{4}")
ADDR_LABEL = re.compile(r"address of principal executive offices|principal executive offices|registered office|head office|corporate headquarters|headquarters|"
                        r"siège social|sitz der gesellschaft|firmensitz|domicilio social|sede legale|注册地址|办公地址|公司地址|主要经营地", re.I)
PHONE_LABEL = re.compile(r"(?:tel(?:ephone)?|phone|ph\.?|fax|mobile|call|téléphone|telefon|teléfono|电话|電話|传真|傳真)[^\d+(]{0,25}$", re.I)


def detect_contacts(lines, text):
    """Find postal addresses and other contact lines in document text."""
    addrs, seen = [], set()
    def add(addr, kind):
        key = re.sub(r"\W+", "", addr.lower())
        # the same address often turns up again with trailing text from the next line: keep the shortest, cleanest one
        if key and 12 < len(addr) < 220 and not any(key.startswith(k[:24]) or k.startswith(key[:24]) for k in seen):
            seen.add(key); addrs.append({"text": addr.strip(" ,:：;"), "kind": kind})
    n = len(lines)
    for i, ln in enumerate(lines):
        if ADDR_LABEL.search(ln):
            after = re.split(ADDR_LABEL, ln)[-1].strip(" :–-")
            block = [after] if len(after) > 8 else []
            for j in range(i - 1, max(-1, i - 4), -1):  # 10-K cover: address sits above its caption
                if lines[j].strip() and not block:
                    block = [lines[k].strip() for k in range(max(0, j - 2), j + 1) if lines[k].strip()]; break
            if not block:
                block = [lines[k].strip() for k in range(i + 1, min(n, i + 4)) if lines[k].strip()]
            kind = "registered office" if re.search(r"registered|sitz|siège|sede legale|domicilio|注册", ln, re.I) else "principal executive offices"
            joined = ", ".join(block)
            if re.search(POSTAL, joined) or re.search(STREET, joined):
                add(joined, kind)
    for i in range(min(n, 120)):
        win = ", ".join(l.strip() for l in lines[i:i + 3] if l.strip())
        m = (re.search(rf"\b\d{{1,6}}[A-Za-z]?\s+[\w.'’ -]{{2,40}}?\b(?:{STREET})\b|P\.?O\.? Box", win)
             or re.search(r"[A-ZÄÖÜ][\wäöüß.-]*(?:straße|strasse|str\.|weg|allee|platz|gasse|damm|ring|laan|straat|gatan|vägen)\s+\d{1,4}[A-Za-z]?", win)
             or re.search(r"[一-鿿]{2,}[路街道]\d{1,4}[号號]", win))
        if m and re.search(POSTAL, win):
            tail = win[m.start():]  # start the address at its street, not at whatever line the window began on
            if re.search(r"[一-鿿]", tail[:3]):  # Chinese: walk back to the province / city
                head = re.search(r"[一-鿿]{2,}[省市区县][一-鿿]*$", win[:m.start()])
                tail = (head.group(0) if head else "") + tail
            add(tail.strip(" ,:：;"), "address")
    phones = []
    # national/US-style numbers, plus any "+CC ..." international number in groups of 1-5 digits (e.g. +33 1 23 45 67 89)
    for m in re.finditer(r"(?<![\w$.,])(?:\+\d{1,3}(?:[\s.-]\(?\d{1,5}\)?){2,6}(?![\d])|(?:\+\d{1,3}[\s.-]?)?(?:\(\d{2,5}\)[\s.-]?|\d{2,5}[\s.-])\d{3,4}[\s.-]?\d{3,5}(?:\s?(?:x|ext\.?)\s?\d{1,5})?(?![\w,]\d))", text):
        raw = m.group(0).strip(); digits = re.sub(r"\D", "", raw)
        if not 9 <= len(digits) <= 15:
            continue
        before = text[max(0, m.start() - 30):m.start()]
        labeled = bool(PHONE_LABEL.search(before))
        intl = raw.startswith("+")
        us = bool(re.fullmatch(r"\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}", raw))
        if not (labeled or intl or us):
            continue
        if re.fullmatch(r"(?:19|20)\d{2}[\s.-]+(?:19|20)\d{2}", raw):
            continue
        kind = "fax" if re.search(r"fax|传真|傳真", before, re.I) else "phone"
        cc = None
        if intl:
            for k in sorted(PHONE_CC, key=len, reverse=True):
                if digits.startswith(k):
                    cc = PHONE_CC[k]; break
        elif us:
            cc = "US/CA"
        if raw not in [p["number"] for p in phones]:
            phones.append({"number": raw, "kind": kind, "country_hint": cc})
    emails = sorted(set(re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", text)))[:6]
    sites = []
    for m in re.finditer(r"\b(?:https?://)?(?:www\.|ir\.|investors?\.)[a-z0-9-]+(?:\.[a-z0-9-]+)+(?:/[^\s,;)]*)?", text, re.I):
        s = m.group(0).rstrip(".")
        if s.lower() not in [x.lower() for x in sites] and not s.lower().endswith(("sec.gov",)):
            sites.append(s)
    return {"addresses": addrs[:5], "phones": phones[:6], "emails": emails, "websites": sites[:5]}


def detect_country(text, contacts, currencies, lang):
    """Vote on the country using incorporation, contacts, currency and language evidence."""
    ev = []
    def vote(name, iso, w, why):
        ev.append({"iso": iso, "name": name, "weight": w, "why": why})
    inc = re.search(r"(?:State|Jurisdiction|Country)\s+or\s+other\s+jurisdiction\s+of\s+incorporation[^\n]*\n?\s*([A-Z][A-Za-z ]{2,30})|(?:incorporated|organi[sz]ed)\s+(?:under the laws of|in)\s+(?:the\s+)?(?:State of\s+)?([A-Z][A-Za-z ]{2,30})", text)
    jur = None
    if inc:
        j = (inc.group(1) or inc.group(2)).strip()
        for st in US_STATES:
            if j.startswith(st):
                jur = st; vote("United States", "US", 3, f"incorporated in {st}"); break
        else:
            for nm, iso in COUNTRIES.items():
                if j.startswith(nm) or nm in j:
                    jur = nm; vote(ISO_NAME.get(iso) or nm, iso, 3, f"incorporated in {nm}"); break
    for a in contacts["addresses"]:
        t = a["text"]
        hit = False
        for nm, iso in COUNTRIES.items():
            if re.search(rf"\b{re.escape(nm)}\b", t):
                vote(ISO_NAME.get(iso) or nm, iso, 4, f"address mentions {nm}"); hit = True; break
        if not hit:
            if re.search(r"\b(?:%s)\b" % "|".join(US_STATES), t) and re.search(r"\b\d{5}(?:-\d{4})?\b", t) or re.search(r",\s*[A-Z]{2}\s+\d{5}", t):
                vote("United States", "US", 4, "US state + ZIP code in address")
            elif any(p in t for p in CA_PROV):
                vote("Canada", "CA", 4, "Canadian province in address")
    for p in contacts["phones"]:
        if p["country_hint"] and "/" not in p["country_hint"]:
            vote(ISO_NAME.get(p["country_hint"]) or p["country_hint"], p["country_hint"], 1.5, f"phone country code {p['number']}")
        elif p["country_hint"]:
            vote("United States", "US", 1, "North American phone format")
    counts = Counter()                       # country names in the text itself: a company that says "Indonesia" 40 times is Indonesian
    for nm, iso in COUNTRIES.items():
        if len(nm) > 3:
            counts[(iso, nm)] += len(re.findall(rf"\b{re.escape(nm)}\b", text[:60000]))
    by_iso = Counter()
    for (iso, nm), n in counts.items():
        by_iso[iso] += n
    for iso, n in by_iso.most_common(2):
        if n >= 3:
            vote(ISO_NAME.get(iso) or iso, iso, min(3.0, 0.25 * n), f"“{next(nm for (i, nm), c in counts.items() if i == iso and c)}” appears {n}× in the text")
    if re.search(r"\bPT\.?\s+[A-Z]", text[:5000]) and re.search(r"\b(Persero|Tbk)\b", text[:20000]):
        vote("Indonesia", "ID", 3.0, "Indonesian company form (PT … Persero/Tbk)")
    reporting = (currencies or {}).get("reporting")
    cmap = {"USD": ("United States", "US"), "GBP": ("United Kingdom", "GB"), "INR": ("India", "IN"), "JPY": ("Japan", "JP"), "CNY": ("China", "CN"),
            "CHF": ("Switzerland", "CH"), "CAD": ("Canada", "CA"), "AUD": ("Australia", "AU"), "SGD": ("Singapore", "SG"), "BRL": ("Brazil", "BR"), "SEK": ("Sweden", "SE")}
    if reporting in cmap:
        vote(*cmap[reporting], 0.8, f"reporting currency {reporting}")
    if lang and lang.get("primary") in ("ja", "ko", "hi", "th", "ru"):
        iso = {"ja": "JP", "ko": "KR", "hi": "IN", "th": "TH", "ru": "RU"}[lang["primary"]]
        vote(ISO_NAME.get(iso, iso), iso, 1, f"document language {lang['name']}")
    if not ev:
        return {"name": None, "iso2": None, "confidence": 0, "evidence": [], "jurisdiction_of_incorporation": jur}
    score = Counter()
    for e in ev:
        score[(e["iso"], e["name"])] += e["weight"]
    (iso, name), top = score.most_common(1)[0]
    total = sum(score.values())
    return {"name": name, "iso2": iso, "confidence": round(min(0.97, top / total * min(1, top / 4 + 0.25)), 2),
            "evidence": [e["why"] for e in ev if e["iso"] == iso][:4], "jurisdiction_of_incorporation": jur}
