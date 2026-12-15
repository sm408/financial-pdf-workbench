"""Supporting breakdowns: link a line of a MAIN statement to the note table that supports it.

    Balance sheet  'Property, plant and equipment, net'  35,836   ->   Note 7 table, row 'Total' 35,836, with its components folded under the line.

The statement keeps its own figure.  A link is made only when a TOTAL of the note table reconciles with the statement figure; the note
reference, the labels and the shape of the table are evidence that decides between candidates and rejects coincidences.  No link means the
line stays exactly as printed.  Contract: docs/BREAKDOWNS.md.   Entry points:  NoteTracker (used while tables are built) and link(doc, ops).
"""

from .constants import (  # noqa: F401
    ACCEPT,
    AMBIGUOUS,
    MAIN,
    STATEMENT_TITLE,
)
from .headings import (  # noqa: F401
    CONTINUED,
    NOTE_WORD,
    NUM_HEAD,
    NoteTracker,
    PARENT_SECTION,
    ROMAN_HEAD,
)
from .references import (  # noqa: F401
    NOTE_KEY,
    PAREN_NOTE,
    REF_LIST,
    ROMAN_REF,
    refs_of,
    strip_refs,
)
from .labels import (  # noqa: F401
    NEGATABLE,
    PHRASES,
    STOP,
    TOTAL_RX,
    similarity,
    tokens,
)
from .tables import (  # noqa: F401
    NUMTOK,
    Tab,
    attr_number,
    sig_digits,
)
from .matching import (  # noqa: F401
    _num,
    _tol,
    build_link,
    candidate,
    components,
    is_total_row,
    period_keys,
    pool_for,
)
from .linking import (  # noqa: F401
    GENERIC,
    _context,
    _crosslink,
    _link,
    _overrides,
    link,
)
