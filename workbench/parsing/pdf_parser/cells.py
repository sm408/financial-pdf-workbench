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


_FIGURE = re.compile(r"^[(+\-\u2212]?\d[\d,. ]*[)%x*]*$")


def _merge_split_columns(rows, hpaths=None):
    """Re-join one logical column that was split into two grid columns.

    Typical cause: a header that spans two grid columns (merged cell) or figures whose parentheses, signs or footnote stars
    hang outside the column edge, so "49,323" and "(17,869)" (or "+223" and "-80") cluster apart.  Two adjacent columns are
    merged when no body row has a value in both and either they carry the same non-empty header, or one header is empty and all
    cells of both columns are figures.  Returns (rows, hpaths).
    """
    if len(rows) < 3 or len(rows[0]) < 3:
        return rows, hpaths
    norm = lambda h: re.sub(r"\s+", " ", (h or "").strip().lower())
    figures = lambda j: all(_FIGURE.match(r[j].strip()) for r in rows[1:] if r[j].strip())
    groups, heads = [[0]], [norm(rows[0][0])]
    for j in range(1, len(rows[0])):
        h, g = norm(rows[0][j]), groups[-1]
        free = not any(r[j] and any(r[k] for k in g) for r in rows[1:])
        same = bool(h) and h == heads[-1]
        blank = (not h or not heads[-1]) and len(g) and g[0] > 0 and figures(j) and all(figures(k) for k in g)
        if free and (same or blank):
            g.append(j)
            heads[-1] = heads[-1] or h
        else:
            groups.append([j])
            heads.append(h)
    if len(groups) == len(rows[0]):
        return rows, hpaths
    out = [[next((r[k] for k in g if r[k]), "") for g in groups] for r in rows]
    for g, h in zip(groups, heads):                         # the merged column keeps whichever header was non-empty
        if h and not out[0][groups.index(g)]:
            out[0][groups.index(g)] = next(rows[0][k] for k in g if norm(rows[0][k]))
    return out, ([next((hpaths[k] for k in g if hpaths[k] and any(hpaths[k])), hpaths[g[0]]) for g in groups] if hpaths else hpaths)


_LABEL_CONT = re.compile(r"(?:\b(?:and|or|of|the|to|in|for|with|from|by|on|at|a|an)|[&,/-])$", re.I)


def _merge_wrapped_labels(rows, styles=None):
    """Join a label that wrapped onto a second line ("... Construction and" / "misc.") back into one row.

    A row with a label but no figures is the tail of the row above when that row has figures and either ends on a
    connector word ("and", "of", "&", ",") or the tail starts in lower case.  Returns (rows, styles).
    """
    out, ost = [rows[0]], [styles[0]] if styles else None
    for i, r in enumerate(rows[1:], 1):
        label, p = (r[0] or "").strip(), out[-1]
        pl = (p[0] or "").strip()
        tail = bool(label) and not any(r[1:]) and len(out) > 1 and any(p[1:]) and pl and not pl.endswith((".", ":", ")"))
        if tail and not re.match(r"(?:o/w|of which)\b", label, re.I) and (_LABEL_CONT.search(pl) or (label[:1].islower() and len(label.split()) <= 4)):
            p[0] = f"{pl} {label}"
            continue
        out.append(r)
        if styles:
            ost.append(styles[i])
    return out, ost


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
