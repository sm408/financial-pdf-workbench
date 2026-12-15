"""Row and table detection from word positions, including borderless and bilingual tables."""

import re
import pymupdf

from .cells import CUR, _clean_table, _cluster, _extract, _inside, _isval, _numeric_ratio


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


def _numeric_layout(page, t):
    """Detect a financial-statement table (label column + aligned figure columns) from word positions.

    PyMuPDF's cell grid is unreliable for these (merged cells, "$" in own columns, shaded rows only),
    so columns are rebuilt from the figures themselves. Returns None if the table isn't of that shape.
    """
    x0, _, x1, _ = t.bbox
    first = next((c for c in t.rows[0].cells if c), None)
    limit = first[2] if first and first[2] < x0 + 0.7 * (x1 - x0) else x0 + 0.3 * (x1 - x0)
    rbs = []
    for r in t.rows:
        rb = pymupdf.Rect(r.bbox)
        ws = page.get_text("words", clip=pymupdf.Rect(rb.x0, rb.y0 + 0.5, rb.x1, rb.y1 - 0.5))
        ws.sort(key=lambda w: (round(w[3] / 3), w[0]))
        rbs.append(ws)
    rects = [tuple(r.bbox) for r in t.rows]
    if any(_fig_lines(ws, limit) >= 2 for ws in rbs):      # PyMuPDF's bands span several printed lines: rebuild rows from the lines themselves
        rbs, rects = _line_rows(page, t, limit)
    hdr_limit = limit
    year_hdr = False
    n_hdr = 0   # leading rows that are column headers (text and/or bare years in the figure area), e.g. "Year Ended December 31," / "2024  2023"
    for ws in rbs[:3]:
        right = [w for w in ws if (w[0] + w[2]) / 2 >= limit and w[4] not in CUR]
        nums = [w for w in right if _isval(w[4]) and not re.fullmatch(r"[)%]+", w[4])]
        text = [w for w in right if not _isval(w[4])]
        yr = lambda w: re.fullmatch(r"(?:19|20)\d{2}", w[4])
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
    bands, nval = [], 0
    for ws in rbs:
        label_words, vals, texts = [], [], []
        for w in ws:
            if w[4] in CUR:
                continue
            if (w[0] + w[2]) / 2 < limit or (not text_mode and not _isval(w[4])):
                label_words.append(w[4])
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
        bands.append((" ".join(label_words), vals, texts))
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
    ext = [[1e9, 0] for _ in range(nn + nt)]
    cells = []
    for label, vals, texts in bands:
        cell = {}
        for w in vals:
            j = min(range(nn), key=lambda k: abs(num_cols[k] - EDGE[num_key](w)))
            cell[j] = (cell.get(j, "") + " " + w[4].lstrip("".join(CUR))).strip()
            ext[j] = [min(ext[j][0], w[0]), max(ext[j][1], w[2])]
        for tx0, tx1, ttext, _ in texts:
            j = nn + min(range(nt), key=lambda k: abs(txt_cols[k] - (tx0 if txt_key == 0 else tx1)))
            cell[j] = (cell.get(j, "") + " " + ttext).strip()
            ext[j] = [min(ext[j][0], tx0), max(ext[j][1], tx1)]
        cells.append((label, cell))
    order = sorted(range(nn + nt), key=lambda j: (ext[j][0] + ext[j][1]) / 2)   # left to right, numeric and text interleaved
    rows = [[label] + [cell.get(j, "") for j in order] for label, cell in cells]
    return {"rows": rows, "ext": [ext[j] for j in order], "hdr_limit": hdr_limit, "text_mode": text_mode, "body_top": body_top,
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
    taken, prev_top = [], y0
    for ln in _visual_lines(page.get_text("words", clip=pymupdf.Rect(x0, max(0, y0 - 110), x1, y0))):
        text = " ".join(w[4] for w in ln["ws"])
        if prev_top - ln["bot"] > 14 or re.fullmatch(r"\(.*\)", text):
            break  # detached from the table, or a "(in millions)" note
        groups = _phrases(ln["ws"])
        if any(g[-1][2] - g[0][0] > 0.6 * (x1 - x0) for g in groups):
            break  # a title spanning the page, not a header
        value = [g for g in groups if (g[0][0] + g[-1][2]) / 2 >= hl]
        if not value:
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
                if cols is None and lone and below is not None and len(below["value"]) >= 2 and w > 1.6 * (anchors[inside[0]]["w"] if len(inside) == 1 else med_w):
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


def _find_tables(page):
    found = []
    for strategy in ("lines", "text"):
        try:
            tabs = page.find_tables(strategy=strategy).tables
        except Exception:
            continue
        for t in tabs:
            raw = _extract(page, t)
            if not raw:
                continue
            bbox = tuple(t.bbox)
            lay = _numeric_layout(page, t)
            numeric, hdr, styles, hpaths = lay is not None, None, None, None
            if numeric:
                rows, styles = lay["rows"], list(lay["styles"])
                hdr, top, hp = _header_above(page, t, lay)
                if hdr:
                    rows, styles, hpaths = [hdr] + rows, [None] + styles, hp
                    bbox = (bbox[0], min(bbox[1], top - 1), bbox[2], bbox[3])
                rows, ridx, cidx = _clean_table(rows, True)
                styles = [styles[i] for i in ridx]
                hpaths = [hpaths[j] for j in cidx] if hpaths else None
            else:
                rows = _clean_table(raw)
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
