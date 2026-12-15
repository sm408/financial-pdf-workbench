"""Cell-level table extraction and cleanup helpers for ruled and unruled tables."""

import os
import re
import pymupdf

from workbench.finance.i18n import numeric_text, strip_note_marks


TESSDATA = os.environ.get("TESSDATA_PREFIX") or r"C:\Program Files\Tesseract-OCR\tessdata"
NUM = re.compile(r"^[\s(\-–$€£₹]*[\d.,]+[)%]?\s*(?:[A-Za-z]{0,3})?$")


def _inside(inner, outer, tol=2):
    cx, cy = (inner[0] + inner[2]) / 2, (inner[1] + inner[3]) / 2
    return outer[0] - tol <= cx <= outer[2] + tol and outer[1] - tol <= cy <= outer[3] + tol


_LEADERS = re.compile(r"(?:\s*[.·…_]){3,}\s*$|^(?:\s*[.·…_]){3,}\s*")


def _strip_leaders(text):
    """Remove dot leaders ("Accounts payable . . . . . .") that connect a label to its figures; a cell of only dots becomes empty."""
    return _LEADERS.sub("", text).strip()


def _clean_table(rows, return_keep=False):
    rows = [[_strip_leaders(strip_note_marks((c or "").replace("\n", " ").strip())) for c in r] for r in rows]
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


_FIGURE = re.compile(r"^[(（+\-\u2212\uff0d△▲]?\s?\d[\d,.， ]*[)）%x*]*$")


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
        free = not any(r[j] and any(r[k] and not (min(len(r[j]), len(r[k])) <= 2 and max(len(r[j]), len(r[k])) >= 4) for k in g) for r in rows[1:])   # a stray 1-2 character cell next to a real figure is not a conflict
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
    out = [[max((r[k] for k in g), key=len) for g in groups] for r in rows]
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


_HEAD_LABELS = re.compile(r"^(?:particulars|items?|description|category|name|details?|notes?|no\.?|number)$", re.I)


def _is_figure_row(r):
    return any(_FIGURE.match(c.strip()) and not re.fullmatch(r"(?:19|20)\d{2}", c.strip()) for c in r[1:] if c.strip())


def _collapse_header(rows, styles=None, max_rows=5):
    """Join a header printed over several grid rows into one row.

    Gridded tables often stack a header ("Gains or losses" / "related to" / "derecognition") over 2-5 rows, bottom-aligned, with
    merged cells repeating text.  The header block is the leading run of rows that hold no figures (years and dates are fine);
    it ends at the first figure row.  A label-only row ("Borrowings") ends the block unless it is a header word ("Particulars").
    Each column keeps its distinct non-empty texts, top to bottom.  Returns (rows, styles); unchanged when there is no multi-row block.
    """
    n = 0
    for r in rows[:max_rows + 1]:
        if _is_figure_row(r):
            break
        cells = [c.strip() for c in r if c.strip()]
        if not cells:
            n += 1
            continue
        if n and not any(c.strip() for c in r[1:]) and not _HEAD_LABELS.match(cells[0]):
            break                                              # a section heading, not more header
        n += 1
    else:
        return rows, styles                                    # no figure row at all: a text table, nothing to collapse
    if n < 2 or n > max_rows or n >= len(rows):
        return rows, styles
    head = []
    for j in range(len(rows[0])):
        seen, parts = set(), []
        for r in rows[:n]:
            t = re.sub(r"\s+", " ", r[j]).strip()
            if t and t.lower() not in seen:
                seen.add(t.lower())
                parts.append(t)
        head.append(" ".join(parts))
    return [head] + rows[n:], ([styles[0]] + styles[n:] if styles else styles)


def _merge_continuation_rows(rows, styles=None):
    """Wrapped cell text and two-line records arrive as extra rows: join them to the row above.

    A body row continues the previous one when it holds no figures and either
    * its first cell is empty or repeats the previous label, and every non-empty cell sits in a column where the previous row
      has text ("No. 60, Zi Gao" under "Lu Zuzi [2021]"; an exhibit's description wrapping onto "10." for "...C44-10."), or
    * it has at least two cells, its label included, all in columns where the previous row has text and the previous row
      carries figures (the English name under a Chinese one: "Hualu Holdings" / "ordinary shares").
    Section headings (a lone label) are never joined.  Returns (rows, styles).
    """
    out, ost = [rows[0]], [styles[0]] if styles else None
    for i, r in enumerate(rows[1:], 1):
        p = out[-1]
        cells = [j for j, c in enumerate(r) if c.strip()]
        lab, plab = r[0].strip(), p[0].strip()
        repeat = bool(lab) and lab == plab
        text_cols = all(p[j].strip() and not _FIGURE.match(p[j].strip()) for j in cells if j)
        cont = False
        if len(out) > 1 and cells and text_cols and any(j for j in cells):
            if repeat:
                cont = True                                                   # same record number: whatever follows is its wrapped text
            elif not lab:
                cont = True                                                   # (text_cols: the cells land on text, so even "10." is wrapped text)
            else:
                cont = len(cells) >= 2 and _is_figure_row(p) and not any(_FIGURE.match(c.strip()) for c in r[1:] if c.strip()) and all(p[j].strip() for j in cells)
        if cont:
            for j in cells:
                if j or not repeat:
                    p[j] = f"{p[j].strip()} {r[j].strip()}".strip() if j else (f"{plab} {lab}".strip() if not repeat else p[j])
            continue
        out.append(r)
        if styles:
            ost.append(styles[i])
    return out, ost


def _split_panels(rows, styles=None):
    """Stack side-by-side panels of one list ("Sr. No. | Name | Country | % ... Sr. No. | Name | Country | %") into a single table.

    Long lists are often typeset in 2-4 columns.  The header's first cell then repeats ("Sr. No." twice); each repeat starts a panel.
    Panels are cut there, their empty columns dropped, and stacked top to bottom when they end up with the same column count.
    Returns (rows, styles); unchanged when the table is not made of repeated panels.
    """
    head = rows[0]
    norm = lambda t: re.sub(r"\s+", " ", (t or "").strip().lower())
    key = norm(head[0]) or next((norm(c) for c in head if norm(c)), "")
    starts = [j for j, c in enumerate(head) if key and norm(c) == key]
    if len(starts) < 2:
        return rows, styles
    cuts = starts + [len(head)]
    panels = []
    for a, b in zip(cuts[:-1], cuts[1:]):
        body = [r[a:b] for r in rows[1:]]
        keep = [j for j in range(b - a) if any(r[j].strip() for r in body) or (head[a + j] or "").strip()]
        panels.append((keep, body, [head[a + j] for j in keep]))
    # the data columns of a panel are the ones that hold data; the header may sit over an empty neighbour column
    shaped = []
    for a, (keep, body, hdr) in zip(starts, panels):
        data = [j for j in range(len(body[0]) if body else 0) if any(r[j].strip() for r in body)]
        shaped.append((data, body))
    if len({len(d) for d, _ in shaped}) != 1 or len(shaped[0][0]) < 2:
        return rows, styles
    out = [[t for t in (head[starts[0]:cuts[1]]) if t.strip()]]
    width = len(shaped[0][0])
    out[0] = (out[0] + [""] * width)[:width]
    for data, body in shaped:
        for r in body:
            cells = [r[j] for j in data]
            if any(c.strip() for c in cells):
                out.append(cells)
    return out, ([styles[0]] + [[None, False]] * (len(out) - 1) if styles else styles)


def _figure_share(rows):
    """Share of body cells (label column excluded) that are figures; ~0 for exhibit lists, 1 for statements."""
    cells = [c.strip() for r in rows[1:] for c in r[1:] if c.strip()]
    return sum(bool(_FIGURE.match(c)) for c in cells) / len(cells) if len(cells) >= 8 else 1.0


def _numeric_ratio(rows):
    cells = [c for r in rows[1:] for c in r[1:] if c]
    return sum(bool(NUM.match(numeric_text(c))) for c in cells) / len(cells) if cells else 0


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
    n = numeric_text(t)          # △4,960 and （4,960） are figures too
    return bool(DATEISH.match(t)) or bool(re.fullmatch(r"[)%]+", n)) or (bool(VAL.match(n)) and bool(re.search(r"[\d—–―-]", n)))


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
