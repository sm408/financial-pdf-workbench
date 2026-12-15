"""Lightweight table wrapper and numeric helpers used while linking."""

import bisect
import re
from workbench.finance import financial

from .labels import tokens


# ----------------------------------------------------------------------------------------------- numbers
NUMTOK = re.compile(r"^\(?[-–−]?\d{1,3}(?:[ ,. '’]\d{3})+(?:[.,]\d{1,4})?\)?$|^\(?[-–−]?\d+(?:[.,]\d{1,4})?\)?$")


def attr_number(s, eu):
    """Parse a numeric cell, or None if it is not a plain number."""
    s = (s or "").strip()
    if not s or len(s) > 24 or not NUMTOK.match(s):
        return None
    n = financial.to_number(s, eu)
    return n


def sig_digits(v):
    """Count of significant digits in a value."""
    s = re.sub(r"\D", "", f"{abs(v):.4f}".rstrip("0").rstrip("."))
    return len(s.strip("0"))


class Tab:
    """A note table prepared for matching: numeric cells per row (values + numeric attr strings), a sorted index per scale."""

    def __init__(self, t):
        self.t, self.rows = t, t["rows"]
        eu = t.get("locale") == "eu"
        self.cells = []                                   # per row: {colkey: number}
        for r in self.rows:
            d = {k: float(v) for k, v in (r.get("values") or {}).items()}
            for k, v in (r.get("attrs") or {}).items():
                n = attr_number(v, eu)
                if n is not None:
                    d["attr:" + k] = n
            self.cells.append(d)
        self.mult = float(t.get("multiplier") or 1)
        self.title = " ".join(x for x in [t.get("title"), (t.get("note") or {}).get("title"), (t.get("note") or {}).get("heading"),
                                          (t.get("table_key") or "").split(".")[-1].replace("-", " ")] if x)
        self.tok = tokens(self.title)
        self._idx = {}
        self.numeric_rows = [i for i, c in enumerate(self.cells) if c]

    def index(self, mult):
        if mult not in self._idx:
            ent = sorted((abs(v) * mult, i, k) for i, c in enumerate(self.cells) for k, v in c.items())
            self._idx[mult] = ([e[0] for e in ent], ent)
        return self._idx[mult]

    def find(self, units, pmult, tmult):
        """(row, col, note value) of cells equal to `units` (absolute amount) when the note table is read at scale `tmult`."""
        keys, ent = self.index(tmult)
        tol = 0.5 * max(pmult, tmult) + 1e-6 if pmult != tmult else max(1e-6 * units, 0.0051)
        lo, hi = bisect.bisect_left(keys, units - tol), bisect.bisect_right(keys, units + tol)
        return [(ent[j][1], ent[j][2]) for j in range(lo, hi)]
