"""Public facade of the server package: re-exports the app and route handlers from their submodules."""
from .core import (  # noqa: F401
    HERE,
    MAX_BYTES,
    app,
    lifespan,
)
from .shared import (  # noqa: F401
    Name,
    _clean_name,
    _doc,
)
from .workspaces import (  # noqa: F401
    _remove_doc_files,
    create_workspace,
    delete_workspace,
    rename_workspace,
    workspaces,
)
from .documents import (  # noqa: F401
    LANG_NAMES,
    _render,
    _safe_folder,
    cancel,
    delete_doc,
    doc_meta,
    doc_meta_info,
    doc_pdf,
    doc_result,
    documents,
    export_xlsx_route,
    export_zip,
    ocr_langs,
    page_image,
    retry,
    upload,
)
from .activity import (  # noqa: F401
    _queue_rows,
    clear_logs,
    log_stats,
    logs,
    queue_state,
)
from .review import review  # noqa: F401
from .pages import (  # noqa: F401
    index,
    tinkerer_page,
)
