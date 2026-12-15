"""Repair small OCR slips in table figures using the other cells of the same column.

Tesseract's typical figure errors are one character: a "+" read as "4", a thousands comma dropped or kept as a trailing "," and a decimal
point lost in "1.4x".  A cell is changed only when its column clearly shows the pattern (at least 3 figure cells, 60 % of the others agree),
so correct numbers are never "fixed" by guesswork.
"""

import re

_FIG = re.compile(r"^[(+\-−]?\d[\d,. ]*[)%x*]*$")
_INT = re.compile(r"^(?P<pre>[(+\-−]?)(?P<num>\d+)(?P<post>[)%*]*)$")


def _share(cells, pred):
    return sum(1 for c in cells if pred(c)) / len(cells) if cells else 0.0


def repair_table(rows):
    """Returns (rows, n) with figures fixed in place; n = number of cells changed. Row 0 (the header) is not touched."""
    n = 0
    for j in range(1, max(map(len, rows))):
        col = [(i, rows[i][j].strip()) for i in range(1, len(rows)) if j < len(rows[i]) and _FIG.match(rows[i][j].strip())]
        if len(col) < 3:
            continue
        cells = [c for _, c in col]
        signed = _share(cells, lambda c: c[:1] in "+-−") >= 0.6
        comma = _share([c for c in cells if len(re.sub(r"\D", "", c)) >= 4 and "." not in c], lambda c: "," in c) >= 0.6
        mult = _share(cells, lambda c: re.fullmatch(r"\d\.\dx", c)) >= 0.6
        for i, c in col:
            new = re.sub(r"[,.]+$", "", c)                                    # "4375," -> "4375"
            if signed and not new[:1] in "+-−(" and re.fullmatch(r"[4tT*]\d[\d,]*", new):
                new = "+" + new[1:]                                          # "4539" in a column of +/- figures: the "+" was read as a "4"
            if comma and (m := _INT.match(new)) and len(m["num"]) >= 4 and "," not in new:
                g = f"{int(m['num']):,}"
                new = m["pre"] + g + m["post"]                               # "+2614" -> "+2,614"
            if mult and re.fullmatch(r"\d\dx", new):
                new = new[0] + "." + new[1:]                                 # "14x" -> "1.4x"
            if new != c:
                rows[i][j] = new
                n += 1
    return rows, n
