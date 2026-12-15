"""Manual layout overrides: user-drawn regions turned into tables."""

import re
import pymupdf

from workbench.finance.i18n import numeric_text

from .cells import _inside, _merge_wrapped_labels
from .rows import _phrases, _row_styles, _visual_lines


# ---------------------------------------------------------------------------------------------- user-drawn layouts
class _Box:
    def __init__(self, bbox):
        self.bbox = tuple(bbox)


def _clear_spot(every, a, b, x0):
    """Where to put a column line inside the free interval [a, b): the middle of the widest stretch that no word of *any* line crosses
    (a header phrase spanning the interval pushes the line aside), else the middle of the interval."""
    best, run = None, None
    for x in range(a, b + 1):
        if x < b and every[x] == 0:
            run = (run[0], x) if run else (x, x)
        elif run:
            if best is None or run[1] - run[0] > best[1] - best[0]:
                best = run
            run = None
    return x0 + (((best[0] + best[1]) / 2) if best and best[1] - best[0] >= 2 else (a + b) / 2)


def guess_layout(page, bbox):
    """Starting point for the layout editor: column boundaries in the white gaps, row boundaries between printed lines.

    A column boundary must cross no word of any *table-like* line (a line with two or more separate phrases: header, figures);
    lines that are a single phrase (a section heading, a footnote) span the columns and are ignored.  If that finds nothing the
    tolerance is relaxed to the old "(nearly) every line" rule.
    """
    x0, y0, x1, y1 = bbox
    words = page.get_text("words", clip=pymupdf.Rect(bbox))
    lines = sorted(_visual_lines(words, 4.0), key=lambda l: l["top"])
    if not lines:
        return {"cols": [], "rows": []}
    width = int(x1 - x0) + 1

    def cover_of(sel):
        cover = [0] * width
        for ln in sel:
            seen = set()
            for w in ln["ws"]:
                seen.update(range(max(0, int(w[0] - x0)), min(width, int(w[2] - x0) + 1)))
            for x in seen:
                cover[x] += 1
        return cover

    every = cover_of(lines)

    def gaps_for(sel, allow):
        cover, out, start = cover_of(sel), [], None
        for x in range(width + 1):
            free = x < width and cover[x] <= allow
            if free and start is None:
                start = x
            if not free and start is not None:
                if x - start >= 4 and start > 0 and x < width:
                    out.append(_clear_spot(every, start, x, x0))
                start = None
        return out

    tabular = [ln for ln in lines if len(_phrases(ln["ws"])) >= 2]
    gaps = gaps_for(tabular, 0) if len(tabular) >= 2 else []
    if not gaps:
        gaps = gaps_for(lines, max(1, 0.06 * len(lines)))
    rows = []
    for a, b in zip(lines, lines[1:]):                         # one boundary per gap between printed lines; skip ones closer than 5 pt (a bold figure on a slightly different baseline)
        y = round((a["bot"] + b["top"]) / 2, 1)
        if not rows or y - rows[-1] >= 5:
            rows.append(y)
    return {"cols": [round(g, 1) for g in gaps], "rows": rows}


def _manual_table(page, bbox, cols, rows_y):
    """A grid from user-drawn lines: words go to the cell their centre falls in."""
    from bisect import bisect_right
    x0, y0, x1, y1 = bbox
    cb = sorted({x0, x1, *[c for c in cols if x0 < c < x1]})
    words = page.get_text("words", clip=pymupdf.Rect(bbox))
    if rows_y:
        rb = sorted({y0, y1, *[y for y in rows_y if y0 < y < y1]})
    else:
        ls = sorted(_visual_lines(words, 4.0), key=lambda l: l["top"])
        rb = [y0] + [(a["bot"] + b["top"]) / 2 for a, b in zip(ls, ls[1:])] + [y1]
    grid = [[[] for _ in range(len(cb) - 1)] for _ in range(len(rb) - 1)]
    for w in sorted(words, key=lambda w: (round(w[3] / 2), w[0])):
        cx, cy = (w[0] + w[2]) / 2, (w[1] + w[3]) / 2
        ci = min(max(bisect_right(cb, cx) - 1, 0), len(cb) - 2)
        ri = min(max(bisect_right(rb, cy) - 1, 0), len(rb) - 2)
        grid[ri][ci].append(w[4])
    rows, rects = [], []
    for ri, r in enumerate(grid):
        cells = [" ".join(c).strip() for c in r]
        if any(cells):
            rows.append(cells)
            rects.append((x0, rb[ri], x1, rb[ri + 1]))
    if len(rows) < 2 or len(cb) < 3:
        return None
    styles = _row_styles(page, _Box(bbox), 0, cb[1], rects)
    isfig = lambda c: bool(re.fullmatch(r"[\s(\-–$€£]*\d[\d.,]*\s*[)%]?", numeric_text(c))) and not re.fullmatch(r"(19|20)\d{2}", c.strip())
    k = next((i for i, r in enumerate(rows) if sum(isfig(c) for c in r[1:]) >= 2), 0)
    if k > 1:                                     # several header lines: fold them into one header row, column by column
        head = [" ".join(r[j] for r in rows[:k] if r[j]).strip() for j in range(len(rows[0]))]
        rows, styles = [head] + rows[k:], [None] + styles[k:]
    rows, styles = _merge_wrapped_labels(rows, styles)         # a label that wrapped onto a second line is one row
    return {"bbox": tuple(bbox), "rows": rows, "strategy": "manual", "numeric": True, "has_header": True, "styles": styles, "hpaths": None}


def apply_override(page, tables, ov):
    """ov = {"tables": [{"bbox": [x0,y0,x1,y1], "cols": [x...], "rows": [y...] | null, "delete": bool}]}.
    A drawn table replaces every detected table it overlaps; `delete` removes the table(s) there (the words become ordinary text)."""
    for spec in (ov or {}).get("tables") or []:
        bb = spec.get("bbox")
        if not bb:
            continue
        tables = [t for t in tables if not _inside(t["bbox"], bb, 4) and not _inside(bb, t["bbox"], 0)]
        if spec.get("delete"):
            continue
        t = _manual_table(page, bb, spec.get("cols") or [], spec.get("rows") or None)
        if t:
            tables.append(t)
    return tables
