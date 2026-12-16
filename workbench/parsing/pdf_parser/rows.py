"""Row and table detection from word positions, including borderless and bilingual tables."""

import re
import pymupdf

from .cells import _LABEL_CONT, CUR, _clean_table, _cluster, _extract, _inside, _isval, _FIGURE, _collapse_header, _figure_share, _split_panels, _merge_continuation_rows, _merge_split_columns, _merge_wrapped_labels, _numeric_ratio


EDGE = {"r": lambda w: w[2], "l": lambda w: w[0], "c": lambda w: (w[0] + w[2]) / 2}


CONNECT = {"dan", "atau", "yang", "dalam", "atas", "pada", "di", "ke", "dari", "untuk", "dengan", "of", "and", "the", "in", "to", "for", "on", "by", "with", "from", "or", "-", ","}


def _fig_lines(ws, limit):
    """How many separate printed lines of a row band carry figures."""
    ys = sorted(round((w[1] + w[3]) / 2, 1) for w in ws if (w[0] + w[2]) / 2 >= limit and _isval(w[4]) and w[4] not in CUR and re.search(r"\d", w[4]))
    n, last = 0, None
    for y in ys:
        n += last is None or y - last > 4
        last = y
    return n


def _line_rows(page, t, limit):
    """Rows from printed lines, for tables without row rules (wrapped bilingual labels, no shading).

    A line with figures is a row. Label-only lines directly above it are part of that row when they continue it (the next line starts in
    lower case, the line ends in a connector such as 'dan'/'of', or the next line is indented). Lines with text only on the right (the
    second-language label) attach to the next figure line. Bold or unrelated label-only lines stay separate rows (section headings)."""
    x0, y0, x1, y1 = t.bbox
    words = page.get_text("words", clip=pymupdf.Rect(x0, y0 - 1, x1, y1 + 1))
    lines = sorted(_visual_lines(words, 2.5), key=lambda l: l["top"])
    bold = []                                           # (y centre, bold) of lines whose text starts in the label column
    for b in page.get_text("dict", clip=pymupdf.Rect(x0, y0 - 1, x1, y1 + 1))["blocks"]:
        for l in (b["lines"] if b["type"] == 0 else []):
            sp = [x for x in l["spans"] if x["text"].strip()]
            if sp and sp[0]["bbox"][0] < limit:
                bold.append(((l["bbox"][1] + l["bbox"][3]) / 2, all((x["flags"] & 16) or re.search(r"bold|black|heavy", x["font"], re.I) for x in sp)))

    def info(l):
        left = [w for w in l["ws"] if (w[0] + w[2]) / 2 < limit]
        figs = [w for w in l["ws"] if (w[0] + w[2]) / 2 >= limit and _isval(w[4]) and w[4] not in CUR and re.search(r"\d", w[4]) and not re.fullmatch(r"[)%]+", w[4])]
        return left, figs

    def is_bold(l):
        yc = (l["top"] + l["bot"]) / 2
        hit = [b for y, b in bold if abs(y - yc) < 3]
        return bool(hit) and all(hit)
    heights = sorted(l["bot"] - l["top"] for l in lines)
    lh = heights[len(heights) // 2] if heights else 9
    rows, pending, open_ = [], [], None

    def rowof(ls):
        ws = [w for l in ls for w in l["ws"]]
        return ws, (x0, min(l["top"] for l in ls) - 1, x1, max(l["bot"] for l in ls) + 1)

    def continues(p, n):
        pl, _ = info(p)
        nl, _ = info(n)
        if not pl:
            return False
        nxt = sorted(nl, key=lambda w: w[0])
        first = nxt[0][4] if nxt else ""
        if is_bold(p):
            return is_bold(n) and (first.isupper() or first[:1].islower()) and n["top"] - p["bot"] <= 0.45 * lh and not sorted(pl, key=lambda w: w[0])[-1][4].endswith(":")
        last = sorted(pl, key=lambda w: w[0])[-1][4].lower().strip(".")
        return (first[:1].islower()) or last in CONNECT or last.endswith("/")

    for l in lines:
        left, figs = info(l)
        if not figs:
            pending.append(l)
            continue
        take, j = [], len(pending)
        while j > 0:
            p, nxt = pending[j - 1], (take[0] if take else l)
            if nxt["top"] - p["bot"] > 1.9 * lh:
                break
            if not info(p)[0] or continues(p, nxt):     # right-only text (2nd language / header) or a wrapped label line
                take.insert(0, p)
                j -= 1
            else:
                break
        for p in pending[:j]:
            if rows and rows[-1] is open_ and continues(rows[-1][-1], p):
                rows[-1].append(p)
            else:
                rows.append([p])
                open_ = rows[-1]
        rows.append(take + [l])
        pending = []
    for p in pending:
        if rows and rows[-1] is open_ and continues(rows[-1][-1], p):
            rows[-1].append(p)
        else:
            rows.append([p])
            open_ = rows[-1]
    out_w, out_r = [], []
    for ls in rows:
        ws, rect = rowof(ls)
        ws.sort(key=lambda w: (round(w[3] / 3), w[0]))
        out_w.append(ws)
        out_r.append(rect)
    return out_w, out_r


def _row_styles(page, t, n_hdr, limit, rects=None):
    """[indent_x, bold] per body row, from the label text's left edge and font weight. Used only to derive hierarchy levels."""
    lines = []
    for b in page.get_text("dict", clip=pymupdf.Rect(t.bbox))["blocks"]:
        if b["type"] != 0:
            continue
        for l in b["lines"]:
            sp = [x for x in l["spans"] if x["text"].strip()]
            if sp and sp[0]["bbox"][0] < limit:
                bold = all((x["flags"] & 16) or re.search(r"bold|black|heavy|semibold", x["font"], re.I) for x in sp)
                lines.append(((l["bbox"][1] + l["bbox"][3]) / 2, sp[0]["bbox"][0], bool(bold)))
    out = []
    for r in (rects if rects is not None else [tuple(x.bbox) for x in t.rows])[n_hdr:]:
        hit = [(x, b) for yc, x, b in lines if r[1] <= yc <= r[3]]
        out.append([round(min(h[0] for h in hit), 1), all(h[1] for h in hit)] if hit else [None, False])
    return out


_LEADER_WORD = re.compile(r"[.·…_]{1,}")


def _label_spans(t, limit):
    """Ruled column spans to the left of the figures, e.g. [Country][Name][Description], else None.

    The figure columns are rebuilt from the numbers, but several *text* columns left of them would otherwise be
    glued into one label.  PyMuPDF's vertical cell edges are reliable for those, so split on them.
    Returns (spans, main) where `main` is the index of the widest span (the row label) or None.
    """
    x0 = t.bbox[0]
    edges = sorted({round(c[k], 1) for r in t.rows for c in r.cells if c for k in (0, 2)})
    cuts = [e for e in edges if x0 + 12 < e < limit - 4]
    if not cuts:
        return None
    pts = [x0] + cuts + [limit]
    if pts[-1] - pts[-2] < 40:                 # a sliver before the first figure column belongs to the span before it
        pts.pop(-2)
    spans = list(zip(pts[:-1], pts[1:]))
    if len(spans) < 2:
        return None
    return spans, max(range(len(spans)), key=lambda i: spans[i][1] - spans[i][0])


class _Widened:
    """A PyMuPDF table seen with a wider bbox (everything else is forwarded unchanged)."""

    def __init__(self, t, bbox):
        self._t, self.bbox = t, bbox

    def __getattr__(self, name):
        return getattr(self._t, name)


def _widen(page, t):
    """Extend a table to the right when figure columns lie just outside its grid.

    Unruled last columns ("Total" in a segment table) are not part of the cell grid.  If at least a quarter of the rows have a
    figure within 90 pt right of the grid, and nothing but figures sits there, the table grows to include them.
    """
    x0, y0, x1, y1 = t.bbox
    zone = pymupdf.Rect(x1 - 2, y0, min(page.rect.width - 20, x1 + 90), y1)
    words = [w for w in page.get_text("words", clip=zone) if (w[0] + w[2]) / 2 > x1]
    figs = [w for w in words if _isval(w[4]) and re.search(r"\d", w[4])]
    if len(figs) < max(3, 0.25 * t.row_count) or len(figs) < 0.7 * len(words):
        return t
    return _Widened(t, (x0, y0, max(w[2] for w in figs) + 3, y1))


def _band_bottom(page, t):
    """Bottom y of a coloured header band (a dark filled rectangle across the top of the table), else None.

    Presentation tables put their column headers on a coloured band, often as several staggered lines ("FY" / "2025",
    "Change" / "FY 25/" / "FY 24").  The band says exactly where the header ends.
    """
    x0, y0, x1, _ = t.bbox
    cells = []
    for d in page.get_drawings():
        f, r = d.get("fill"), d["rect"]
        if f and sum(f[:3]) <= 2.4 and r.height <= 70 and y0 - 12 <= r.y0 <= y0 + 14:
            cells.append(r)                                  # white / pale fills are zebra stripes, not a band
    if not cells or max(r.x1 for r in cells) - min(r.x0 for r in cells) < 0.8 * (x1 - x0):
        return None                                          # the band is drawn as one rectangle per header cell: they must add up to the table width
    return max(r.y1 for r in cells)


def _figure_start(page, t):
    """Left edge of the first ruled column that mostly holds figures (None if there is none)."""
    edges = sorted({round(c[k], 1) for r in t.rows for c in r.cells if c for k in (0, 2)})
    top = t.rows[0].bbox[3]
    words = [w for w in page.get_text("words", clip=pymupdf.Rect(t.bbox)) if (w[1] + w[3]) / 2 > top]
    for a, b in zip(edges[:-1], edges[1:]):
        col = [w for w in words if a <= (w[0] + w[2]) / 2 < b]
        figs = [w for w in col if _isval(w[4]) and re.search(r"\d", w[4])]
        if len(figs) >= 3 and len(figs) >= 0.5 * len(col):
            return a
    return None


def _grid_header(page, t):
    """The ruled header row of a wide text/figure table as (bottom_y, [(x0, x1, text)]), or None.

    Used when several text columns sit left of the figures: the header band is printed on two baselines, so line-based row
    building mixes its words into the first data row.  Cells come straight from the grid, which reads them correctly.
    """
    cells = [c for c in t.rows[0].cells if c]
    if len(cells) < 5:
        return None
    b, out = t.rows[0].bbox, []
    for c in cells:
        ws = [w for w in page.get_text("words", clip=pymupdf.Rect(c[0], b[1] - 6, c[2], b[3]))
              if c[0] <= (w[0] + w[2]) / 2 <= c[2] and b[1] - 6 <= (w[1] + w[3]) / 2 <= b[3]]
        ws.sort(key=lambda w: (round(w[1] / 6), w[0]))
        text = " ".join(w[4] for w in ws)
        if not text or re.fullmatch(r"[\d.,%()\s-]+", text):
            return None
        out.append((c[0], c[2], text))
    return b[3], out


def _text_header_row(page, t, limit):
    """The first ruled row as (bottom_y, [(x0, x1, text)]) when it is plainly a header: text over two or more figure columns, no digits.

    Without this, a header with no years in it is read as part of the first line of figures. Only fires when the figures start
    directly underneath: a row of years or sub-headings below it belongs to the header, and the normal header logic reads those.
    """
    cells = [c for c in t.rows[0].cells if c]
    b = t.rows[0].bbox
    if t.row_count < 3 or b[3] - b[1] > 90 or len(cells) < 3:
        return None
    nxt = t.rows[1].bbox
    below = " ".join(w[4] for w in page.get_text("words", clip=pymupdf.Rect(limit, nxt[1] + 0.5, t.bbox[2], nxt[3] - 0.5)))
    if not re.search(r"\d{1,3}(?:[,，]\s?\d{3})+", below) or re.search(r"(?<![\d,.])(?:19|20)\d{2}(?![\d,.])", below):
        return None
    out = []
    for c in cells:
        ws = [w for w in page.get_text("words", clip=pymupdf.Rect(c)) if c[0] <= (w[0] + w[2]) / 2 <= c[2] and c[1] <= (w[1] + w[3]) / 2 <= c[3]]
        ws.sort(key=lambda w: (round(w[1] / 6), w[0]))
        text = " ".join(w[4] for w in ws)
        if re.search(r"\d", text):
            return None
        out.append((c[0], c[2], text))
    if sum(1 for a, z, text in out if text and (a + z) / 2 >= limit) < 2:
        return None
    return b[3], out


def _h_rules(page, x0, x1, y0, y1):
    """y positions of horizontal rules (solid or dotted) spanning most of the table width."""
    cover = {}
    for d in page.get_drawings():
        for it in d["items"]:
            if it[0] == "l" and abs(it[1].y - it[2].y) < 1:
                y, w = it[1].y, abs(it[2].x - it[1].x)
            elif it[0] == "re" and it[1].height < 2:
                y, w = it[1].y0, it[1].width
            else:
                continue
            if y0 - 2 <= y <= y1 + 2:
                cover[round(y)] = cover.get(round(y), 0) + w
    return sorted(y for y, w in cover.items() if w >= 0.6 * (x1 - x0))


def _fill_bands(rows, mids, rules, always, orphan):
    """Rows between two horizontal rules are one record whose cells may be merged vertically (a country spanning
    its airports, "Concession" centred on two lines).  Within each band: figures printed on a line of their own
    move onto the label line; a label's continuation line ("(Nantes ...)") rejoins it; and columns that hold exactly one value
    are copied to every row of the band: the `always` columns (a country spanning its airports) unconditionally, the `orphan`
    columns only when that value was printed on a line of its own (a centred "Concession"), never a value that sits on a record's line.

    rows are body rows (label first); mids are the rows' vertical centres.  Rows are edited in place; returns the indices of the rows to keep.
    """
    band = lambda y: sum(r < y for r in rules)
    dropped, moved = set(), set()
    groups = {}
    for i, y in enumerate(mids):
        groups.setdefault(band(y), []).append(i)
    for idx in groups.values():
        for i in idx:                                          # value-only line -> the label line without those values
            r = rows[i]
            if not r[0] and any(r[1:]):
                tgt = next((k for k in idx if k != i and rows[k][0] and all(not rows[k][j] for j in range(1, len(r)) if r[j])), None)
                if tgt is not None:
                    for j in range(1, len(r)):
                        if r[j]:
                            rows[tgt][j], r[j] = r[j], ""
                            moved.add((tgt, j))
                    dropped.add(i)                          # its content now lives on the label line
        prev = None
        for i in idx:                                       # continuation of the label above: "(Nantes Atlantique, ...)", "misc."
            if i in dropped:
                continue
            r = rows[i]
            lab = (r[0] or "").strip()
            if prev is not None and lab and not any(r[1:]) and any(rows[prev][1:]) and (lab[0] == "(" or lab[0].islower() or _LABEL_CONT.search(rows[prev][0].strip())):
                rows[prev][0] = f"{rows[prev][0].strip()} {lab}"
                dropped.add(i)
                continue
            prev = i
        live = [i for i in idx if i not in dropped]
        if len(live) > 1:
            for j in list(always) + list(orphan):
                vals = {rows[i][j] for i in live if rows[i][j]}
                if len(vals) == 1 and (j in always or any((i, j) in moved for i in live)):
                    v = vals.pop()
                    for i in live:
                        if rows[i][0]:
                            rows[i][j] = rows[i][j] or v
    return [i for i in range(len(rows)) if i not in dropped]


def _numeric_layout(page, t):
    """Detect a financial-statement table (label column + aligned figure columns) from word positions.

    PyMuPDF's cell grid is unreliable for these (merged cells, "$" in own columns, shaded rows only),
    so columns are rebuilt from the figures themselves. Returns None if the table isn't of that shape.
    """
    x0, _, x1, _ = t.bbox
    first = next((c for c in t.rows[0].cells if c), None)
    limit = first[2] if first and first[2] < x0 + 0.7 * (x1 - x0) else x0 + 0.3 * (x1 - x0)
    fs = _figure_start(page, t)
    if fs and fs - limit > 40:      # the label area (one or several ruled text columns) ends where the first figure column starts
        limit = fs - 4
    rbs = []
    for r in t.rows:
        rb = pymupdf.Rect(r.bbox)
        # a row's cell union can be narrower than the table (only the shaded column is a cell): always clip the full width
        ws = page.get_text("words", clip=pymupdf.Rect(x0, rb.y0 + 0.5, x1, rb.y1 - 0.5))
        ws.sort(key=lambda w: (round(w[3] / 3), w[0]))
        rbs.append(ws)
    rects = [(x0, r.bbox[1], x1, r.bbox[3]) for r in t.rows]
    if any(_fig_lines(ws, limit) >= 2 for ws in rbs):      # PyMuPDF's bands span several printed lines: rebuild rows from the lines themselves
        rbs, rects = _line_rows(page, t, limit)
    lead = 0                                                # centred page-title lines inside the grid's box ("CONSOLIDATED BALANCE SHEETS")
    for ws in rbs:
        if not ws or any(re.search(r"\d", w[4]) for w in ws) or min(w[0] for w in ws) <= x0 + 0.12 * (x1 - x0):
            break
        lead += 1
    if 0 < lead < len(rbs) - 2:
        rbs, rects = rbs[lead:], rects[lead:]
    gh = _grid_header(page, t) if _label_spans(t, limit) else None
    plain = None
    if not gh and _band_bottom(page, t) is None:
        gh = plain = _text_header_row(page, t, limit)
    if gh:                                                  # take the header band out of the body rows
        keep = [i for i, ws in enumerate(rbs)]
        rbs = [[w for w in ws if (w[1] + w[3]) / 2 >= gh[0]] for ws in rbs]
        keep = [i for i, ws in enumerate(rbs) if ws]
        rbs, rects = [rbs[i] for i in keep], [rects[i] for i in keep]
    hdr_limit = limit
    year_hdr = False
    n_hdr = 0   # leading rows that are column headers (text and/or bare years in the figure area), e.g. "Year Ended December 31," / "2024  2023"
    for ws in rbs[:3]:
        right = [w for w in ws if (w[0] + w[2]) / 2 >= limit and w[4] not in CUR]
        nums = [w for w in right if _isval(w[4]) and not re.fullmatch(r"[)%]+", w[4])]
        text = [w for w in right if not _isval(w[4])]
        yr = lambda w: re.fullmatch(r"(?:(?:19|20)\d{2}(?:/(?:19|20)?\d{2})?|[HQ][1-4]|FY(?:\d{2,4})?|%)", w[4])   # "2026", "2026/2025", "H1", "Q3", "FY", "%"
        if (nums and all(yr(w) for w in nums)) or (text and all(yr(w) or re.fullmatch(r"\d{1,2},?", w[4]) for w in nums)):  # "December 31, 2024"
            n_hdr += 1
            year_hdr = year_hdr or bool(nums)
        else:
            break
    body_top = rects[n_hdr][1] if 0 < n_hdr < len(rects) else None
    rbs_all = rbs
    if body_top is None:
        n_hdr = 0
    else:
        rbs = rbs[n_hdr:]
    starts = []  # where the figures really start: leftmost number in rows whose right side is all figures
    for ws in rbs:
        right = [w for w in ws if (w[0] + w[2]) / 2 >= limit and w[4] not in CUR]
        if right and all(_isval(w[4]) for w in right):
            starts.append(min(w[0] for w in right))
    if starts:
        limit = max(limit, min(starts) - 6)
    text_rows = sum(1 for i, ws in enumerate(rbs) if i > 2 and any((w[0] + w[2]) / 2 >= limit and not _isval(w[4]) and w[4] not in CUR for w in ws))
    text_mode = text_rows > 0.15 * len(rbs)     # real text columns ("Not applicable", "January 2028"), not just wrapped labels
    if text_mode and n_hdr and not year_hdr:    # a text table's first row is its own header: leave it in the body
        n_hdr, body_top, rbs = 0, None, rbs_all
    seg = _label_spans(t, limit) if text_mode else None
    if seg and sum(1 for ws in rbs for w in ws if (w[0] + w[2]) / 2 < seg[0][seg[1]][0]) < 3:
        seg = None                                    # nothing printed outside the label column: not a multi-column label area
    bb = None if gh else _band_bottom(page, t)             # (a ruled header row already told us where the header ends)
    if bb is not None:                                    # header lines = every line lying inside the coloured band
        nb = sum(1 for r in rects if r[3] <= bb + 4)
        if n_hdr < nb < len(rbs_all):
            n_hdr, body_top, rbs, year_hdr = nb, rects[nb][1], rbs_all[nb:], True
    bands, nval, sides = [], 0, []
    for ws in rbs:
        label_words, vals, texts = [], [], []
        for w in ws:
            if w[4] in CUR or _LEADER_WORD.fullmatch(w[4]) or re.fullmatch(r"※\d{0,2}", w[4]):   # currency symbols, dot leaders and ※3 marks are not content
                continue
            if (w[0] + w[2]) / 2 < limit or (not text_mode and not _isval(w[4])):
                label_words.append(w)
            elif vals and w[4] in ("to", "-", "–", "/", "&") and re.fullmatch(r"(?:19|20)\d{2}", vals[-1][4]) and abs(vals[-1][3] - w[3]) < 3 and 0 <= w[0] - vals[-1][2] <= 8:
                vals[-1][4] += " " + w[4]               # "2026 to 2030": a range, not a figure plus a phrase
                vals[-1][2] = w[2]
            elif vals and re.fullmatch(r"(?:19|20)\d{2}", w[4]) and re.search(r" (?:to|-|–|/|&)$", vals[-1][4]) and 0 <= w[0] - vals[-1][2] <= 8:
                vals[-1][4] += " " + w[4]
                vals[-1][2] = w[2]
            elif not _isval(w[4]):                   # text-column word: merge words on one line into a phrase
                if texts and abs(texts[-1][3] - w[3]) < 3 and w[0] - texts[-1][1] <= 8:
                    texts[-1][1], texts[-1][2] = w[2], texts[-1][2] + " " + w[4]
                else:
                    texts.append([w[0], w[2], w[4], w[3]])
            elif text_mode and texts and abs(texts[-1][3] - w[3]) < 3 and 0 <= w[0] - texts[-1][1] <= 8:
                texts[-1][1], texts[-1][2] = w[2], texts[-1][2] + " " + w[4]   # "Model 3", "January 2028": digits inside a phrase
            elif vals and re.fullmatch(r"[)%]+", w[4]):
                vals[-1][4] += w[4]
                vals[-1][2] = w[2]
            elif vals and re.fullmatch(r"\d{3}(?:[.,]\d+)?", w[4]) and re.fullmatch(r"[(\-]*\d{1,3}", vals[-1][4]) and 0 <= w[0] - vals[-1][2] < 4.5:
                vals[-1][4] += w[4]  # "1 234" printed with a narrow space
                vals[-1][2] = w[2]
            else:
                vals.append(list(w))
        nval += len(vals)
        if seg:                                       # several ruled text columns left of the figures: label = the widest, the rest are columns
            parts = [[] for _ in seg[0]]
            for w in label_words:
                parts[next((k for k, (a, b) in enumerate(seg[0]) if a <= (w[0] + w[2]) / 2 < b), len(parts) - 1)].append(w[4])
            sides.append([" ".join(p) for p in parts])
            bands.append((sides[-1][seg[1]], vals, texts))
        else:
            bands.append((" ".join(w[4] for w in label_words), vals, texts))
    if nval < 2:
        return None
    num_key, num_cols = None, []
    if nval:
        for key, f in EDGE.items():  # right-, left- or centre-aligned: whichever gives the fewest columns
            cols = _cluster([f(w) for _, v, _ in bands for w in v])
            if not num_cols or len(cols) < len(num_cols):
                num_key, num_cols = key, cols
    txt_key, txt_cols = 0, []
    if any(tx for _, _, tx in bands):
        for k in (0, 1):                                  # left edge or right edge, whichever gives fewer columns
            cl = _cluster([t[k] for _, _, tx in bands for t in tx], gap=14)
            if not txt_cols or len(cl) < len(txt_cols):
                txt_key, txt_cols = k, cl
    nn, nt = len(num_cols), len(txt_cols)
    other = [k for k in range(len(seg[0])) if k != seg[1]] if seg else []
    ext = [[1e9, 0] for _ in range(nn + nt)] + [list(seg[0][k]) for k in other]
    cells = []
    for bi, (label, vals, texts) in enumerate(bands):
        cell = {nn + nt + n: sides[bi][k] for n, k in enumerate(other) if sides[bi][k]}
        for w in vals:
            j = min(range(nn), key=lambda k: abs(num_cols[k] - EDGE[num_key](w)))
            cell[j] = (cell.get(j, "") + " " + w[4].lstrip("".join(CUR))).strip()
            ext[j] = [min(ext[j][0], w[0]), max(ext[j][1], w[2])]
        for tx0, tx1, ttext, _ in texts:
            j = nn + min(range(nt), key=lambda k: abs(txt_cols[k] - (tx0 if txt_key == 0 else tx1)))
            cell[j] = (cell.get(j, "") + " " + ttext).strip()
            ext[j] = [min(ext[j][0], tx0), max(ext[j][1], tx1)]
        cells.append((label, cell))
    order = sorted(range(nn + nt + len(other)), key=lambda j: (ext[j][0] + ext[j][1]) / 2)   # left to right, numeric and text interleaved
    rows = [[label] + [cell.get(j, "") for j in order] for label, cell in cells]
    if seg:
        rules = _h_rules(page, t.bbox[0], t.bbox[2], t.bbox[1], t.bbox[3])
        mids = [(r[1] + r[3]) / 2 for r in rects[n_hdr:]]
        if rules and len(mids) == len(rows):
            side_cols = [1 + order.index(nn + nt + n) for n, k in enumerate(other)]
            left = [c for c, k in zip(side_cols, other) if k < seg[1]]              # columns left of the label: a spanning "Country"
            right = [c for c in side_cols if c not in left] + [1 + k for k, j in enumerate(order) if nn <= j < nn + nt]
            kept = _fill_bands(rows, mids, rules, left, right)
            if len(kept) < len(rows):
                rows, rects = [rows[i] for i in kept], rects[:n_hdr] + [rects[n_hdr + i] for i in kept]
    header = None
    if gh and (seg or plain):
        def hdr_for(a, b):
            best = max(gh[1], key=lambda c: min(b, c[1]) - max(a, c[0]))
            return best[2] if min(b, best[1]) - max(a, best[0]) > 0 else ""
        lab = hdr_for(*seg[0][seg[1]]) if seg else " ".join(text for a, z, text in gh[1] if text and z <= min(ext[j][0] for j in order) + 2)
        header = [lab] + [hdr_for(*ext[j]) for j in order]
    return {"rows": rows, "header": header, "ext": [ext[j] for j in order], "hdr_limit": hdr_limit, "text_mode": text_mode, "body_top": body_top,
            "styles": _row_styles(page, t, n_hdr, limit, rects)}


def _fill_down(rows):
    """Vertically merged cells ("California" spanning two rows) come out blank below the first row: inherit the label above."""
    last = ""
    for r in rows[1:]:
        if r[0]:
            last = r[0] if any(r[1:]) else ""
        elif last and any(r[1:]):
            r[0] = last
    return rows


def _visual_lines(words, tol=4.0):
    """Group words into visual lines. Cells are often vertically centred, so baselines a few points apart are one line."""
    lines = []
    for w in sorted(words, key=lambda w: -w[3]):
        for ln in lines:
            if abs(ln["bot"] - w[3]) <= tol:
                ln["ws"].append(w)
                break
        else:
            lines.append({"bot": w[3], "ws": [w]})
    for ln in lines:
        ln["ws"].sort(key=lambda w: w[0])
        ln["bot"], ln["top"] = max(w[3] for w in ln["ws"]), min(w[1] for w in ln["ws"])
    return sorted(lines, key=lambda ln: -ln["bot"])


def _phrases(ws, gap=5.5):
    """Split a line into phrases: inside a phrase words are ~3pt apart, header columns are further."""
    groups, g = [], [ws[0]]
    for a, b in zip(ws, ws[1:]):
        if b[0] - a[2] > gap:
            groups.append(g)
            g = []
        g.append(b)
    groups.append(g)
    return groups


def _header_above(page, t, lay):
    """Column headers above the table, assembled per column.

    The bottom header line gives one *leaf* phrase per figure column; every phrase above it stacks onto the leaf it is
    centred over. A phrase that is centred over several leaves ("Common Stock" over Shares + Amount) is shared by all of
    them, and a lone wide label on its own line ("Year Ended December 31,") is shared by every column.
    Returns (header_row, top_y) or (None, None).
    """
    x0, y0, x1, _ = t.bbox
    y0 = lay.get("body_top") or y0
    ext = lay["ext"]
    n, hl = len(ext), lay["hdr_limit"]
    num_ctr = [(a + b) / 2 for a, b in ext]
    taken, prev_top, skipped = [], y0, False
    above = [w for w in page.get_text("words", clip=pymupdf.Rect(x0, max(0, y0 - 110), x1, y0 + 12)) if (w[1] + w[3]) / 2 < y0 - 1]   # words of the first body row start above y0: leave them out
    for ln in _visual_lines(above):
        text = " ".join(w[4] for w in ln["ws"])
        gap = 8 if taken else max(14, y0 - t.bbox[1] + 8)   # the first header line may sit anywhere in a header row that is part of the grid
        if prev_top - ln["bot"] > gap or re.fullmatch(r"\([^()]*\)", text):
            break  # detached from the table, or a "(in millions)" note
        groups = _phrases(ln["ws"])
        if any(g[-1][2] - g[0][0] > 0.6 * (x1 - x0) for g in groups):
            break  # a title spanning the page, not a header
        value = [g for g in groups if (g[0][0] + g[-1][2]) / 2 >= hl]
        if not value:
            if not taken and not skipped:   # one section line ("Income statement") may sit between the header and the first row
                skipped, prev_top = True, ln["top"]
                continue
            break
        if all(min(abs(c - (g[0][0] + g[-1][2]) / 2) for c in num_ctr) > 60 for g in value):
            break  # nowhere near the figure columns: a title
        taken.append({"top": ln["top"], "groups": groups, "value": value})
        prev_top = ln["top"]
    if not taken:
        return None, None, None

    # anchors: leaf phrases of the bottom line when they line up 1:1 with the figure columns, else the figure columns
    leaves = [(g[0][0], g[-1][2]) for g in taken[0]["value"]]
    if len(leaves) == n - 1 and ext[-1][0] > leaves[-1][1]:         # unheaded last column (2nd-language labels) right of every header leaf
        leaves.append((ext[-1][0], ext[-1][1]))
    if len(leaves) == n and all(abs((a + b) / 2 - c) <= 70 for (a, b), c in zip(leaves, num_ctr)):
        anchors = [{"cx": (a + b) / 2, "w": b - a, "x0": a, "x1": b} for a, b in leaves]
    else:
        anchors = [{"cx": c, "w": max(12.0, b - a), "x0": a, "x1": b} for c, (a, b) in zip(num_ctr, ext)]
    med_w = sorted(a["w"] for a in anchors)[len(anchors) // 2]

    cells = [[] for _ in range(n + 1)]                         # per column: (line index from top, x, text)
    for li, line in enumerate(reversed(taken)):                # top line first
        lone = len(line["value"]) == 1
        below = taken[len(taken) - li - 2] if li < len(taken) - 1 else None
        info = []
        for g in line["groups"]:
            gx0, gx1 = g[0][0], g[-1][2]
            info.append({"g": g, "x0": gx0, "x1": gx1, "text": " ".join(w[4] for w in g), "cx": (gx0 + gx1) / 2,
                         "inside": [j for j, a in enumerate(anchors) if gx0 - 2 <= a["cx"] <= gx1 + 2] if (gx0 + gx1) / 2 >= hl else None})
        for k, it in enumerate(info):
            if it["inside"] is None:                           # left of the figures: the row-label column's header
                cells[0].append((li, it["x0"], it["text"]))
                continue
            inside, w = it["inside"], it["x1"] - it["x0"]
            if len(inside) >= 2:
                cols = list(range(inside[0], inside[-1] + 1))
            else:
                # a phrase centred over a run of columns ("Year Ended December 31," over 2024 | 2023 | 2022): its centre equals the
                # run's centre and the run is not much wider than the phrase. Columns claimed by other phrases are off limits.
                taken_by_others = {j for m, o in enumerate(info) if m != k and o["inside"] for j in o["inside"]}
                cols = None
                for lo in range(n):
                    for hi in range(n - 1, lo, -1):
                        run = range(lo, hi + 1)
                        if any(j in taken_by_others for j in run) or (inside and inside[0] not in run):
                            continue
                        mid = (anchors[lo]["x0"] + anchors[hi]["x1"]) / 2
                        if abs(mid - it["cx"]) <= 8 and anchors[hi]["x1"] - anchors[lo]["x0"] <= 1.6 * w and (cols is None or len(run) > len(cols)):
                            cols = list(run)
                if cols is None and lone and below is not None and len(below["value"]) >= 2 and w > 1.6 * (anchors[inside[0]]["w"] if len(inside) == 1 else med_w) and w >= 0.45 * (anchors[-1]["x1"] - anchors[0]["x0"]):
                    cols = list(range(n))                      # a lone wide label on its own line is shared by every column
                if cols is None and inside:
                    cols = inside
                if cols is None:
                    near = min(range(n), key=lambda j: abs(anchors[j]["cx"] - it["cx"]))
                    if abs(anchors[near]["cx"] - it["cx"]) > 60:
                        continue
                    cols = [near]
            for j in cols:
                cells[j + 1].append((li, it["x0"], it["text"]))
    hdr = [" ".join(t for _, _, t in sorted(c)) for c in cells]
    paths = []
    for c in cells:   # one piece per printed header line, top to bottom: ["Year Ended December 31,", "2024"]
        by_line = {}
        for li, x, t_ in sorted(c):
            by_line.setdefault(li, []).append(t_)
        paths.append([" ".join(v) for _, v in sorted(by_line.items())])
    return hdr, min(l["top"] for l in taken), paths


class _LineRow:
    def __init__(self, bbox, text):
        self.bbox, self.cells = bbox, [bbox]
        self.text = text


class _WordTable:
    """A table assembled from printed lines when PyMuPDF's detectors find none (OCR text has no rules to follow)."""
    synthetic = True

    def __init__(self, lines):
        x0, x1 = min(l["ws"][0][0] for l in lines) - 3, max(l["ws"][-1][2] for l in lines) + 3
        self.bbox = (x0, min(l["top"] for l in lines) - 2, x1, max(l["bot"] for l in lines) + 2)
        self.rows = [_LineRow((x0, l["top"] - 1, x1, l["bot"] + 1), " ".join(w[4] for w in l["ws"])) for l in lines]
        self.row_count, self.col_count = len(lines), 1

    def extract(self):
        return [[r.text] for r in self.rows]


def _tables_from_words(page, min_fig_lines=4):
    """Candidate tables on a page without rules: runs of printed lines that carry figures, plus the header lines just above.

    A line is a figure line when it has a label and at least two separate figure words, or three figure words.  A run needs
    `min_fig_lines` figure lines with no gap of more than ~3 line heights; up to three header lines above it (units, years, titles of
    columns) are taken along.  Returns [] when the page has no such run.
    """
    words = [w for w in page.get_text("words") if w[4].strip()]
    lines = sorted(_visual_lines(words, 4.0), key=lambda l: l["top"])
    if len(lines) < min_fig_lines:
        return []
    isfig = lambda w: _isval(w[4]) and re.search(r"\d", w[4]) and not re.fullmatch(r"[)%]+", w[4])
    figline = [sum(1 for w in l["ws"] if isfig(w)) >= 2 for l in lines]
    lh = sorted(l["bot"] - l["top"] for l in lines)[len(lines) // 2] or 9
    out, i = [], 0
    while i < len(lines):
        if not figline[i]:
            i += 1
            continue
        j = i
        while j + 1 < len(lines) and (figline[j + 1] or (lines[j + 1]["top"] - lines[j]["bot"] < 1.2 * lh and j + 2 < len(lines) and figline[j + 2])) and lines[j + 1]["top"] - lines[j]["bot"] < 3 * lh:
            j += 1
        if sum(figline[i:j + 1]) >= min_fig_lines:
            top = i
            while top > 0 and i - top < 3 and lines[top]["top"] - lines[top - 1]["bot"] < 2.2 * lh and not figline[top - 1] and len(lines[top - 1]["ws"]) <= 12:
                top -= 1
            out.append(_WordTable(lines[top:j + 1]))
        i = j + 1
    return out


def _find_tables(page, words_ok=False):
    found = []
    for strategy in ("lines", "text") + (("words",) if words_ok else ()):
        if strategy == "words":
            if found:
                break                                   # PyMuPDF found tables: the line-based fallback is only for pages where it found none
            tabs = _tables_from_words(page)
        else:
            try:
                tabs = page.find_tables(strategy=strategy).tables
            except Exception:
                continue
        for t in tabs:
            if not getattr(t, "synthetic", False):
                t = _widen(page, t)
            raw = t.extract() if getattr(t, "synthetic", False) else _extract(page, t)
            if not raw:
                continue
            bbox = tuple(t.bbox)
            lay = _numeric_layout(page, t)
            if lay is not None and lay.get("text_mode") and not getattr(t, "synthetic", False) and _figure_share(_clean_table(raw)) < 0.2:
                lay = None                      # an exhibit list / schedule of text: the ruled grid reads it better than rebuilt figure columns
            numeric, hdr, styles, hpaths = lay is not None, None, None, None
            if numeric:
                rows, styles = lay["rows"], list(lay["styles"])
                hdr, top, hp = (lay["header"], bbox[1], [[h] for h in lay["header"]]) if lay.get("header") else _header_above(page, t, lay)
                if hdr:
                    rows, styles, hpaths = [hdr] + rows, [None] + styles, hp
                    bbox = (bbox[0], min(bbox[1], top - 1), bbox[2], bbox[3])
                rows, ridx, cidx = _clean_table(rows, True)
                styles = [styles[i] for i in ridx]
                hpaths = [hpaths[j] for j in cidx] if hpaths else None
                if hdr or not any(_FIGURE.match(c.strip()) for c in rows[0][1:] if c.strip()):   # first row is a header (no figures)
                    rows, hpaths = _merge_split_columns(rows, hpaths)
                if not hdr:                                           # no assembled header: the first rows may be a stacked header
                    rows, styles = _collapse_header(rows, styles)
                    rows, styles = _split_panels(rows, styles)
                rows, styles = _merge_continuation_rows(rows, styles)
                rows, styles = _merge_wrapped_labels(rows, styles)
            else:
                rows = _clean_table(raw)
                rows = _merge_split_columns(rows)[0]
                rows = _collapse_header(rows)[0]
                rows = _split_panels(rows)[0]
                rows = _merge_continuation_rows(rows)[0]
                rows = _merge_wrapped_labels(rows)[0]
            if rows and ((lay and lay.get("text_mode")) or not numeric) and _numeric_ratio(rows) < 0.3:
                rows = _fill_down(rows)
            if len(rows) < 2 or len(rows[0]) < 2:
                continue
            if strategy == "text" and (len(rows) < 3 or _numeric_ratio(rows) < 0.4):
                continue  # text strategy is noisy; keep only numeric, financial-looking grids
            if any(_inside(bbox, b["bbox"], 0) for b in found):
                continue
            found.append({"bbox": bbox, "rows": rows, "strategy": strategy, "numeric": numeric,
                          "has_header": bool(hdr), "styles": styles, "hpaths": hpaths})
        if found:
            break  # ruled tables found; don't add noisy text-based ones
    return found
