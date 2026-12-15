"""Structured finance view of a parse result: no geometry, one record per row.

build(result) -> {"schema", "document", "tables": [...]}
  table  = {table_id, statement, title, page, units, multiplier, currency, periods, columns, rows, checks}
  column = {key, header[L1..L4], period, period_type, measure}          (column dimensions: header levels 1-4)
  row    = {row_id, level 1-4, path[L1..L4], label, kind, concept, values{column key: number}}  (row dimensions: hierarchy 1-4)
facts(doc) -> tidy long format, one fact per (row, column).
"""

from .columns import (  # noqa: F401
    BOILER,
    CONT_RX,
    DURATION,
    MONTH,
    NOTES_RX,
    YEAR_RX,
    _mk,
    _n,
    _shared_prefix,
    clean_pieces,
    parse_column,
    parse_date,
    slug,
    table_locale,
)
from .tables import (  # noqa: F401
    TOTAL_RX,
    _levels,
    _merge_wrapped,
    _pack_equity,
    _periods,
    _repair_totals,
    _subtotals,
    build_table,
)
from .document import (  # noqa: F401
    PARENT_HEAD,
    build,
    entity_key,
    merge_continuations,
)
from .selection import (  # noqa: F401
    STATEMENT_WORDS,
    STMT_NAME,
    STRONG_TITLE,
    WEAK_TITLE,
    _NOUN,
    _find_anchor,
    _stmt_score,
    demote_strays,
)
from .corrections import (  # noqa: F401
    _append,
    _continues,
    _renumber,
    _row,
    _split_at,
    apply_corrections,
    assign_paths,
)
from .facts import (  # noqa: F401
    facts,
)
