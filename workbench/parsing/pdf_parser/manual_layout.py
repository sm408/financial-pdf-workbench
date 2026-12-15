"""Manual layout overrides: user-drawn regions turned into tables."""

import re
import pymupdf

from .cells import _inside
from .rows import _row_styles, _visual_lines


# ---------------------------------------------------------------------------------------------- user-drawn layouts
class _Box:
    def __init__(self, bbox):
        self.bbox = tuple(bbox)


def guess_layout(page, bbox):
    """Starting point for the layout editor: column boundaries at the white gaps shared by (nearly) every line, row boundaries between printed lines."""
    x0, y0, x1, y1 = bbox
    words = page.get_text("words", clip=pymupdf.Rect(bbox))
    lines = sorted(_visual_lines(words, 2.5), key=lambda l: l["top"])
    if not lines:
        return {"cols": [], "rows": []}
    n = len(lines)
    width = int(x1 - x0) + 1
    cover = [0] * width
    for ln in lines:
        seen = set()
        for w in ln["ws"]:
            for x in range(max(0, int(w[0] - x0)), min(width, int(w[2] - x0) + 1)):
                seen.add(x)
        for x in seen:
            cover[x] += 1
    gaps, start = [], None
    for x in range(width + 1):
        free = x < width and cover[x] <= max(1, 0.06 * n)
        if free and start is None:
            start = x
        if not free and start is not None:
            if x - start >= 4 and start > 0 and x < width:
                gaps.append(x0 + (start + x) / 2)
            start = None
    rows = [round((a["bot"] + b["top"]) / 2, 1) for a, b in zip(lines, lines[1:])]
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
        ls = sorted(_visual_lines(words, 2.5), key=lambda l: l["top"])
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
    isfig = lambda c: bool(re.fullmatch(r"[\s(\-–$€£]*\d[\d.,]*\s*[)%]?", c)) and not re.fullmatch(r"(19|20)\d{2}", c.strip())
    k = next((i for i, r in enumerate(rows) if sum(isfig(c) for c in r[1:]) >= 2), 0)
    if k > 1:                                     # several header lines: fold them into one header row, column by column
        head = [" ".join(r[j] for r in rows[:k] if r[j]).strip() for j in range(len(rows[0]))]
        rows, styles = [head] + rows[k:], [None] + styles[k:]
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
