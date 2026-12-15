"""Parse page specs such as '1-3,5,8-' into page indices."""

import re

from .errors import PdfToolsError


# ----------------------------------------------------------------------------- page specs
def parse_pages(spec, n):
    """'1,3-5,8-end' / 'odd' / 'even' / 'all' / 'last' / list of ints  ->  sorted-by-spec list of 0-based indexes."""
    if isinstance(spec, (list, tuple)):
        idx = [int(p) - 1 for p in spec]
    else:
        spec = str(spec or "all").strip().lower()
        idx = []
        for part in re.split(r"[,\s]+", spec):
            if not part:
                continue
            if part == "all":
                idx += range(n)
            elif part == "odd":
                idx += range(0, n, 2)
            elif part == "even":
                idx += range(1, n, 2)
            elif part == "last":
                idx.append(n - 1)
            else:
                m = re.fullmatch(r"(\d+|end|last)?(?:-(\d+|end|last)?)?", part)
                if not m:
                    raise PdfToolsError(f"bad page spec '{part}'")
                a, b = m.group(1), m.group(2)
                val = lambda x, d: d if x in (None, "") else (n if x in ("end", "last") else int(x))
                lo = val(a, 1)
                hi = lo if "-" not in part else val(b, n)
                idx += range(lo - 1, hi) if lo <= hi else range(lo - 1, hi - 2, -1)
    bad = [i + 1 for i in idx if not 0 <= i < n]
    if bad:
        raise PdfToolsError(f"page {bad[0]} is out of range (document has {n} pages)")
    return idx
