"""Shared helpers for the engine benchmark."""
import re

CUR = "$€£¥₹"
DASH = {"—", "–", "-"}


def norm_cell(s):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    s = s.lstrip(CUR).strip()
    return "-" if s in DASH else s


def finalize(rows):
    """Common clean-up so engines are scored on structure, not formatting: strip currency signs,
    drop empty rows/columns, fold stray ')' / '%' columns into the neighbouring figure."""
    rows = [[norm_cell(c) for c in r] for r in rows]
    rows = [r for r in rows if any(r)]
    if not rows:
        return rows
    n = max(map(len, rows))
    rows = [r + [""] * (n - len(r)) for r in rows]
    for j in range(n - 1, 0, -1):
        vals = {r[j] for r in rows if r[j]}
        if vals and vals <= {")", "%", ")%"}:
            for r in rows:
                r[j - 1] += r[j]
                r[j] = ""
    keep = [i for i in range(n) if any(r[i] for r in rows)]
    return [[r[i] for i in keep] for r in rows]


def words_of(s):
    return re.findall(r"[a-z0-9]+", s.lower().replace("’", "").replace("'", ""))
