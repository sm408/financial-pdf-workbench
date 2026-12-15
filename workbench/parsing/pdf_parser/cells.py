"""Cell-level table extraction and cleanup helpers for ruled and unruled tables."""

import os
import re
import pymupdf


TESSDATA = os.environ.get("TESSDATA_PREFIX") or r"C:\Program Files\Tesseract-OCR\tessdata"
NUM = re.compile(r"^[\s(\-–$€£₹]*[\d.,]+[)%]?\s*(?:[A-Za-z]{0,3})?$")


def _inside(inner, outer, tol=2):
    cx, cy = (inner[0] + inner[2]) / 2, (inner[1] + inner[3]) / 2
    return outer[0] - tol <= cx <= outer[2] + tol and outer[1] - tol <= cy <= outer[3] + tol


def _clean_table(rows, return_keep=False):
    rows = [[(c or "").replace("\n", " ").strip() for c in r] for r in rows]
    alive = [i for i, r in enumerate(rows) if any(r)]
    rows = [rows[i] for i in alive]
    if not rows:
        return (rows, alive, []) if return_keep else rows
    n = max(map(len, rows))
    rows = [r + [""] * (n - len(r)) for r in rows]
    # financial statements put "$" and trailing ")"/"%" in their own columns; fold them into the number
    for j in range(n - 1, -1, -1):
        vals = {r[j] for r in rows if r[j]}
        if vals and vals <= {"$", "€", "£", "¥", "₹"} and j + 1 < n:
            for r in rows:
                if r[j]:
                    r[j + 1] = (r[j] + r[j + 1]).strip()
                r[j] = ""
        elif vals and vals <= {")", "%", ")%"} and j > 0:
            for r in rows:
                if r[j]:
                    r[j - 1] += r[j]
                r[j] = ""
    keep = [i for i in range(n) if any(r[i] for r in rows)]
    out = [[r[i] for i in keep] for r in rows]
    return (out, alive, keep) if return_keep else out


def _numeric_ratio(rows):
    cells = [c for r in rows[1:] for c in r[1:] if c]
    return sum(bool(NUM.match(c)) for c in cells) / len(cells) if cells else 0


def _extract(page, t):
    """Cell text from words inside each cell bbox (Table.extract() can scramble characters)."""
    rows = []
    for r in t.rows:
        row = []
        for cell in r.cells:
            if not cell:
                row.append("")
                continue
            words = page.get_text("words", clip=pymupdf.Rect(cell))
            words.sort(key=lambda w: (round(w[3] / 3), w[0]))
            row.append(" ".join(w[4] for w in words))
        rows.append(row)
    return rows


CUR = {"$", "€", "£", "¥", "₹"}
VAL = re.compile(r"^[(\-–—$€£₹]*[\d.,]*[)%]*$")


DATEISH = re.compile(r"^(?:\d{1,2}[./-]){1,2}(?:19|20)\d{2}$|^(?:19|20)\d{2}年(?:\d{1,2}月(?:\d{1,2}日)?)?$|^FY\s?\d{2,4}$|^[HQ][1-4](?:/\d{2,4})?$", re.I)


def _isval(t):
    return bool(DATEISH.match(t)) or bool(re.fullmatch(r"[)%]+", t)) or (bool(VAL.match(t)) and bool(re.search(r"[\d—–-]", t)))


def _with_header(t):
    """Rows with a header row first. If the header wasn't found above the table, it may be the table's own first
    row (label + year/date cells) — promote it instead of inventing a blank one."""
    rows = t["rows"]
    if t["has_header"]:
        return rows
    first = [c for c in rows[0][1:] if c]
    if first and all(re.search(r"(?<!\d)(?:19|20)\d{2}(?!\d)|^[HQ][1-4]\b|^FY", c) and len(c) <= 24 and not re.search(r"[,.]\d{3}(?!\d)", c) for c in first):
        return rows
    return [[""] * len(rows[0])] + rows


def _cluster(vals, gap=10):
    vals = sorted(vals)
    groups, cur = [], [vals[0]]
    for v in vals[1:]:
        if v - cur[-1] > gap:
            groups.append(cur)
            cur = []
        cur.append(v)
    groups.append(cur)
    return [sum(g) / len(g) for g in groups]
