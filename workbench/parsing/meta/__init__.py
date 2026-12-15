"""Document-level metadata for financial PDFs: entity, periods, currencies, scale, contacts, country, language.

Everything is heuristic and returns evidence + confidence so the UI can show *why* a value was picked.
Works from the parsed blocks (so OCR'd scans are covered too) plus the PDF's native properties.
"""

from .language import (  # noqa: F401
    LANG_NAME,
    SCRIPTS,
    SIMPLIFIED,
    STOP,
    TRADITIONAL,
    detect_language,
)
from .currency import (  # noqa: F401
    DE_FR_ES,
    ISO,
    MULT,
    SCALE_PAT,
    SYMBOLS,
    WORDS,
    detect_currencies,
    detect_currencies_simple,
    detect_scale,
)
from .periods import (  # noqa: F401
    DATE,
    LOCAL_END,
    MONTHS,
    PERIOD_RE,
    detect_periods,
)
from .entity import (  # noqa: F401
    DOCTYPES,
    EXACT,
    GENERIC,
    LEGAL,
    NAME_RE,
    SUFFIX,
    SUFFIX_EXTRA,
    detect_doctype,
    detect_entity,
    detect_identifiers,
)
from .contacts import (  # noqa: F401
    ADDR_LABEL,
    CA_PROV,
    COUNTRIES,
    ISO_NAME,
    PHONE_CC,
    PHONE_LABEL,
    POSTAL,
    STREET,
    US_STATES,
    detect_contacts,
    detect_country,
)
from .extract import (  # noqa: F401
    _pdf_date,
    extract,
)
