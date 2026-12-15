"""Parse and strip note references (e.g. 'Note 5') from row labels."""

import re


# ----------------------------------------------------------------------------------------------- note references on statement lines
ROMAN_REF = re.compile(r"(?<![A-Za-z])([IVX]{1,6})\.(\d{1,3})(?![\d.]*[A-Za-z])")
PAREN_NOTE = re.compile(r"\(?\bnotes?\.?\s*(\d{1,3}[a-z]?(?:\s*(?:[,&]|and)\s*\d{1,3}[a-z]?)*)\)?", re.I)
REF_LIST = re.compile(r"^\d{1,3}[a-z]?(?:\s*[,;/&]\s*\d{1,3}[a-z]?)*$", re.I)
NOTE_KEY = re.compile(r"^(notes?|catatan|nota|note-?ref|ref|附注)", re.I)


def refs_of(row):
    """[{'section','num','raw'}] cited by a statement line: a notes column ('2g,2h,5'), roman refs in the label ('V.3 XVII.1'), '(Note 5)'."""
    out, seen = [], set()

    def add(sec, num, raw):
        k = (sec, num)
        if k not in seen:
            seen.add(k)
            out.append({"section": sec, "num": num, "raw": raw})

    for lab in (row.get("label") or "", row.get("label_alt") or ""):
        for m in ROMAN_REF.finditer(lab):
            add(m.group(1), m.group(2), m.group(0))
        for m in PAREN_NOTE.finditer(lab):
            for tok in re.findall(r"\d{1,3}[a-z]?", m.group(1)):
                add(None, re.match(r"\d+", tok).group(0), tok)
    for k, v in (row.get("attrs") or {}).items():
        v = (v or "").strip()
        if not NOTE_KEY.match(k) or len(v) > 30:
            continue
        for m in ROMAN_REF.finditer(v):                       # a notes column that prints 'V.45' or 'V.43 XVII.4'
            add(m.group(1), m.group(2), m.group(0))
        if not REF_LIST.match(v):
            continue
        toks = re.split(r"\s*[,;/&]\s*", v)
        for i, tok in enumerate(toks):
            m = re.match(r"(\d{1,3})([a-z])?$", tok, re.I)
            if m and (not m.group(2) or i == len(toks) - 1 or not re.match(r"\d+[a-z]$", toks[-1], re.I)):
                if m.group(2) and i < len(toks) - 1:
                    continue                                   # '2g,2h,5': policy references (digit+letter) before the real note are dropped
                add(None, m.group(1), tok)
    return out


def strip_refs(label):
    """Remove note references (roman numerals, '(Note 5)') from a label."""
    s = ROMAN_REF.sub(" ", label or "")
    s = PAREN_NOTE.sub(" ", s)
    return re.sub(r"\s+", " ", s).strip(" -–—:.")
