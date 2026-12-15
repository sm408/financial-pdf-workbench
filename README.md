# Financial PDF Workbench

Turn annual reports, 10-Ks, quarterly filings and bilingual statements into **structured, validated finance data** — and keep it correct.

* **Parse** any text or scanned PDF: pages are split into labelled regions (heading, text, header/footer, table, image) with real row/column tables, including borderless statements, wrapped bilingual labels and multi-page statements.
* **Structure** every table as one JSON record per row — hierarchy levels 1–4, column header levels 1–4, standard table ids (`TSLA.BS`, `PERTAMINA.CF.parent`), standard concepts (`TotalAssets`, `NetCashOperating`), periods and units. No coordinates.
* **Validate** inside tables (components sum to totals, assets = liabilities + equity, cash-flow roll, equity roll-forward), across tables (net income, cash, equity) and against facts (SEC XBRL, a second table engine).
* **Correct** in place: edit numbers, labels, levels, concepts, columns; edits survive re-parsing and are re-validated live.
* **Consolidate** filings of a company across years into master tables with restatements tracked.
* **Ingest**: enter a ticker and fetch its public reports (SEC EDGAR, IR pages, manual URLs) into the library.
* **Search** every line of every document (also in the second language) — `Ctrl+K`.
* **Tinker** with PDFs at `/tinkerer`: merge, split, reorder, delete pages, unlock, save / save-as.

## Quick start (Windows)

```powershell
pip install -r requirements.txt
python -m uvicorn workbench.server:app --port 8765          # or: bash scripts/restart_server.sh
# open http://localhost:8765
```

Scanned pages need **Tesseract** (default `C:\Program Files\Tesseract-OCR`, override `TESSDATA_PREFIX`). Optional extras are listed in `requirements-optional.txt`
(RapidOCR for Chinese/Japanese/Korean scans, Playwright for HTML filings and UI tests, Docling for second opinions).

## A tour

| Page | What it is for |
|---|---|
| **Overview** | Counts, validation score, tables that need a look, quality by statement, recent documents. |
| **Library** | Workspaces, folders, queue with per-page progress, history, logs. Open a document: **Finance** (structured tables, editing, checks, *Verify*), **Parsed** (regions over the page image), **Meta**. |
| **Entities** | One company, every filing: statements merged across years, restatements flagged, Excel master workbook. |
| **Pipeline** | Ticker → catalog of annual / interim / earnings / proxy reports → download → parse. Settings hold your SEC contact. |
| **Scan** | Drop (or paste) a PDF or image, pick a page, get its tables and text, draw table areas if needed, export Markdown / Excel / CSV / JSON. Nothing is added to the library. |
| **Tinkerer** (`/tinkerer`) | PDF page organiser and tools. |
| **Search** (`Ctrl+K`) | Lines, tables, documents and commands. |

## Documentation

* [User guide](docs/USER_GUIDE.md) — day-to-day use, editing, verifying, exporting
* [Architecture](docs/ARCHITECTURE.md) — modules, data flow, storage, processes
* [Parsing](docs/PARSING.md) — how tables are rebuilt (ruled, unruled, bilingual, multi-page, equity)
* [Finance schema](docs/FINANCE_SCHEMA.md) — `finance-json/1`
* [Validation](docs/VALIDATION.md) — every rule and what a failure means
* [API](docs/API.md) — all endpoints
* [Ingest pipeline](docs/INGEST.md) — SEC, IR crawler, manual URLs, politeness rules
* [OmniRoute delegation](tasks/README.md) — cheap-model worker for menial tasks
* [Operations](docs/OPERATIONS.md) — settings, environment variables, tests, benchmarks, troubleshooting
* [Progress log](docs/PROGRESS.md) and the original [10x plan](docs/PLAN_10X.md)

## Tests

Tests are plain scripts (not pytest): each prints `PASS`/`FAIL` lines and exits non-zero on failure.

```powershell
python tests/unit/test_ingest_unit.py     # offline, no server needed
python tests/unit/test_pdftools.py        # offline
python tests/api/test_finance_api.py      # needs the running server on :8765
```

The `api/` and `ui/` tests talk to the **running** server (`http://localhost:8765`); see [Operations](docs/OPERATIONS.md#tests).

## Repository layout

```
workbench/            the application (Python package; run it with  python -m uvicorn workbench.server:app --port 8765)
  server/             app assembly: lifespan, routers, workspaces, documents, queue/logs, static pages
  api/                HTTP routers: finance, entities, ingest, insights, tools/, platform/ (data-platform export formats)
  core/               database, job queue, full-text search
  parsing/            PDF -> blocks and tables: pdf_parser/, pdf_tools/, meta/, ocr_engines, fitz_helpers
  finance/            statements: structure/ (tables -> finance-json), breakdown/ (note linking), validate, concepts, consolidate, xbrl, second_opinion
  exports/            Excel writers (parsed document, finance statements)
  ingest/             SEC EDGAR / IR-site discovery and download pipeline
static/               the web UI (HTML, CSS, JS)
tests/                unit/ (no server), api/ (needs the running server), ui/ (Playwright), fixtures/ (PDFs, fake IR site)
tools/                developer utilities: sample generators, benchmarks, profiling
bench/                OCR / parser accuracy benchmarks
scripts/              restart_server.sh      server.bat   start / stop / restart on Windows
docs/                 guides and references
data/, logs/, exports/, ss/  local state and scratch output (git-ignored)
```

## Contributing and license

See [CONTRIBUTING.md](CONTRIBUTING.md). Released under the [MIT License](LICENSE).
