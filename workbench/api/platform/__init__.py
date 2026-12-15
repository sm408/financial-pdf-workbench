"""Data-platform export: the parsed library re-shaped into the three response formats of the target API.

  GET  /api/v1/companies[/{company_id}]   -> [ {company record} ]
  POST /api/v1/text-blocks                -> {pageSize, count, pageNum, totalToSkip, data:[text blocks]}
  POST /api/v1/metrics                    -> {pageIndex, pageSize, totalCount, totalPages, items:[metric time series]}

Request bodies follow the target API: {"pageIndex": 1, "pageSize": 10000, "companyId": "tesla", "granularity": "year",
"metricIds": ["total_assets"], "toCurrency": "USD"}.  Unknown fields are null; nothing is invented.
"""

from .helpers import (  # noqa: F401
    ISO2,
    ISO3,
    LANG,
    STD,
    iso,
    now,
    oid,
    router,
    slug,
    snake,
    ym,
)
from .library import (  # noqa: F401
    _company_ids,
    _docs,
    _need,
    _result,
)
from .company import (  # noqa: F401
    company_record,
)
from .text_blocks import (  # noqa: F401
    text_blocks,
)
from .metrics import (  # noqa: F401
    _periods,
    metric_items,
)
from .routes import (  # noqa: F401
    KINDS,
    PageReq,
    TextReq,
    companies,
    company,
    metrics_ep,
    text_blocks_ep,
)
from .downloads import (  # noqa: F401
    _attach,
    _company_files,
    _dump,
    _zip,
    export_company_zip,
    export_everything,
    export_one,
    full_document,
)
