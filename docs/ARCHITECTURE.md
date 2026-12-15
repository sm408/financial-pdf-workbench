# Architecture

```
PDF ──► workbench/parsing/pdf_parser/ ──► data/results/<id>.json   (regions, tables as grids, per-block styles, header paths, meta)
            │                    │
   workers (ProcessPool)         ├──► workbench/finance/structure/ ──► finance-json/1 ──► workbench/finance/validate.py (checks, quality)
   OCR (workbench/parsing/ocr_engines.py)          │         ▲                │
                                 │   corrections (DB)       ├──► workbench/api/finance.py  /api/docs/{id}/finance.json
                                 │                          ├──► workbench/core/search.py       FTS5 index, dashboard numbers
                                 │                          ├──► workbench/finance/consolidate.py  entity master tables (workbench/api/entities.py)
                                 │                          ├──► workbench/finance/xbrl.py         SEC XBRL cross-check
                                 │                          └──► workbench/finance/second_opinion.py  Docling on weak pages
         workbench/parsing/meta/ (entity, FY, currency, scale, language, country, contacts)
         workbench/ingest/ (SEC EDGAR / IR crawler / URLs) ──► library ──► parse
```

## Modules

| Module | Role |
|---|---|
| `workbench/server/` | FastAPI app: workspaces, documents, uploads, results, exports; mounts the routers below; serves `static/`. |
| `workbench/core/jobs.py` | Queue, worker pool, live progress (shared memory), cancel, re-parse keeping the previous result, post-parse indexing hook. |
| `workbench/parsing/pdf_parser/` | PDF → regions and tables. See [Parsing](PARSING.md). `PDF_LOCK` guards PyMuPDF (not thread-safe); parallelism is by process. |
| `workbench/parsing/ocr_engines.py` | Tesseract by default; RapidOCR (PaddleOCR models) for CJK when installed. |
| `workbench/finance/financial.py`, `workbench/parsing/meta/` | Statement titles, units, locale-aware numbers; document metadata. |
| `workbench/finance/structure/` | Grid → finance-json: columns, rows, levels, concepts, continuation merging, equity packing, corrections replay. |
| `workbench/finance/concepts.py` | Standard concepts and multilingual label patterns. |
| `workbench/finance/validate.py` | Within-table, cross-table checks, quality score. See [Validation](VALIDATION.md). |
| `workbench/api/finance.py` | `finance.json`, Excel export, corrections CRUD. |
| `workbench/api/entities.py`, `workbench/finance/consolidate.py` | Entities, aliases, multi-year master tables, restatements. |
| `workbench/ingest/`, `workbench/api/ingest.py` | Ticker resolution, EDGAR catalog, IR crawl, download to PDF, jobs. |
| `workbench/core/search.py`, `workbench/api/insights.py` | Global search, dashboard, XBRL check, second opinion endpoints. |
| `workbench/finance/xbrl.py` | Compare statement lines with SEC `companyfacts`. |
| `workbench/finance/second_opinion.py` | Run Docling (in `.venv`) on pages whose checks fail; compare figures. |
| `workbench/parsing/pdf_tools/`, `workbench/api/tools/` | Merge, split, reorder, delete, unlock, protect, versions (Tinkerer). |
| `workbench/core/db.py` | SQLite (`data/app.db`). |

## Storage

`data/files/<id>.pdf` source · `data/results/<id>.json` parse result · `data/versions/` PDF versions (Tinkerer) · `data/cache/` page images, SEC caches · `data/app.db`.

SQLite tables: `workspaces`, `documents`, `versions`, `corrections`, `entity_alias`, `settings`, `catalog`, `ingest_jobs`, `logs` (with `page`/`stage` columns), and the search index `fin_tables`, `fin_rows`, `fin_fts`.

## Processes and threads

* Server: one uvicorn process (no auto-reload on Windows — use `scripts/restart_server.sh`).
* Parsing: a `ProcessPoolExecutor` (`PARSE_WORKERS`, default `min(4, cores-2)`), one chunk of pages per worker; progress per page through shared memory; cancel kills the pool.
* Parallel parsing is ≈1.5× faster at best (each page runs ≈2.4× slower with 4 workers: memory-bound), so large PDFs mostly benefit from not blocking the UI.
* Second opinion runs in a subprocess of the benchmark virtualenv so Docling's 1.7 GB never enters the server.

## Design rules

1. The parse result is the source of truth; **everything structured is derived on demand** (`structure.build`) so improvements apply to old results without re-parsing, except where the grid itself changes (parser).
2. User corrections are an overlay of ordered operations replayed after the build; they survive re-parse and can be undone.
3. A statement id is only given to tables that are really statements (title match, figure columns, first hit per basis) — everything else is `ENTITY.TBL.slug`.
4. Never discard a previous good result until the new one is complete.
