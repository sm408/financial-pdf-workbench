"""Auto-ingest: ticker -> catalog of public reports -> download as PDF -> parse -> consolidate.

Sources
  sec   SEC EDGAR (US filers): 10-K / 10-Q / 20-F / 40-F, earnings-release 8-Ks (item 2.02), proxy statements (DEF 14A). Filings are HTML, so they are
        printed to PDF with headless Chromium; PDF documents are downloaded as they are. REQUIRES your contact in the SEC user agent (Settings).
  ir    A company investor-relations page: crawl (headless Chromium, depth 2, same domain) for PDF links. Works only where the site allows it.
  url   Manually added PDF links.
Polite by design: identifying User-Agent, <= 5 requests/s to SEC, one download at a time, robots-style restraint (no deep crawling).
"""

from .settings import (  # noqa: F401
    FORM_KIND,
    KINDS,
    NeedContact,
    _last,
    _lock,
    sec_ua,
    set_setting,
    setting,
)
from .sec import (  # noqa: F401
    _throttle,
    _tickers,
    edgar_catalog,
    resolve,
    sec_get,
)
from .catalog import (  # noqa: F401
    _printed_ok,
    classify,
    ir_catalog,
)
from .fetch import (  # noqa: F401
    earnings_exhibit,
    fetch_pdf,
    html_to_pdf,
)
from .library import (  # noqa: F401
    add_to_library,
    download_one,
    pipeline_ws,
    upsert,
)
from .sync import (  # noqa: F401
    run_sync,
    submit,
)
