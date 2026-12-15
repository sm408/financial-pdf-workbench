"""pdftools — a small PDF tinkering library on top of PyMuPDF.

    from workbench.parsing.pdf_tools import *
    doc = open_pdf("in.pdf", password="secret")          # unlocks if a password is needed
    apply_ops(doc, [{"op": "delete", "pages": "2,5-7"}, {"op": "rotate", "pages": "odd", "angle": 90},
                    {"op": "sort", "by": "number"}, {"op": "normalize", "size": "A4"}])
    save_bytes(doc)                                      # -> bytes

    merge([("a.pdf", None), ("b.pdf", "pw")])            # -> bytes
    split(doc, every=10)                                 # -> [bytes, ...]
    unlock("locked.pdf", "pw")                           # -> bytes, no password / restrictions

Pages are **1-based** everywhere in the public API. Page specs are strings: "1,3-5", "2-end", "odd", "even", "all", "last".
Command line:  python pdftools.py info|merge|split|delete|rotate|sort|normalize|unlock|protect ...  (see --help)
"""

from .errors import (  # noqa: F401
    PAPER,
    PasswordRequired,
    PdfToolsError,
    WrongPassword,
)
from .files import (  # noqa: F401
    OPS,
    _is_encrypted,
    _is_restricted,
    append,
    info,
    merge,
    open_pdf,
    protect,
    save_bytes,
    set_metadata,
    split,
    unlock,
)
from .pagespec import (  # noqa: F401
    parse_pages,
)
from .page_ops import (  # noqa: F401
    assemble,
    delete_pages,
    duplicate_pages,
    insert_blank,
    keep_pages,
    reorder,
    reverse,
    rotate_pages,
)
from .ordering import (  # noqa: F401
    _replace,
    is_blank,
    printed_number,
    sort_pages,
)
from .cleanup import (  # noqa: F401
    _tesseract,
    auto_rotate,
    crop_margins,
    deskew,
    normalize,
    remove_blank,
)
from .dispatch import (  # noqa: F401
    _cli,
    apply_ops,
)
