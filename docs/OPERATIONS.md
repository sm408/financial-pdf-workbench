# Operations

## Run

```bash
bash scripts/restart_server.sh        # stops the old process, starts uvicorn on :8765 without auto-reload (reload hangs on Windows)
```

Logs: `logs/server.log` (written by the script) and the **Logs** tab in the UI (per-page parse events, filterable, with size statistics and *Clear…* by age or size; stored in the `logs` table). Data lives in `data/` (back it up as a whole).

## Settings and environment

| Name | Where | Meaning |
|---|---|---|
| `SEC_USER_AGENT` / Settings `sec_user_agent` | env / Pipeline → Settings | Contact for SEC requests ("Name email"). |
| `PARSE_WORKERS` | env | Worker processes for parsing (default `min(4, cores-2)`). |
| `TESSDATA_PREFIX` | env | Tesseract language data (default `C:\Program Files\Tesseract-OCR\tessdata`). |
| `OCR_ENGINE` | env | `auto` (RapidOCR for CJK if installed) / `tesseract` / `rapidocr`. |

## Optional components

| Component | Install | Used for |
|---|---|---|
| Tesseract | system | OCR of scanned pages |
| RapidOCR + onnxruntime | `pip install rapidocr onnxruntime` | CJK scans, photographed pages |
| Playwright + Chromium | `pip install playwright && playwright install chromium` | SEC HTML filings → PDF, IR crawling, UI screenshots/tests |
| Docling (in `.venv`) | see `bench/` | Second opinion on weak pages; benchmarks |

## Tests

Most test files call the running server (start it first). Run them from the project folder; those that open PDFs directly need the project's Python (not `python -I`).

| Test | Covers |
|---|---|
| `tests/api/test_finance_api.py` | finance.json, standard ids, validation, corrections, Excel, undo |
| `tests/api/test_consolidation.py` | multi-year master tables, restatements (synthetic Acme) |
| `tests/unit/test_ingest_unit.py` | classification, SEC contact rule |
| `tests/unit/test_table_golden.py` | table extraction on 26 one-page fixtures vs recorded snapshots (about 15 s, `--update` to re-record) |
| `python tools/ocr_eval.py` | OCR accuracy on screenshot-resolution renders of the table fixtures (figures and all cells) |
| `tests/unit/test_scan_layout.py` | Quick-scan upload conversion, layout guesses (no word cut by a column line), OCR + drawn areas |
| `tests/unit/test_multilingual.py` | negatives, titles, units, dates and line items in 17 languages; a Japanese half-year report end to end (about 15 s) |
| `tests/unit/test_table_values.py` | tables whose column headings carry no date still show their figures; note-reference columns stay out; Indian digit grouping (about 4 s) |
| `tests/unit/test_table_cleaning.py` | table clean-up helpers (merged columns, wrapped labels, bands) |
| `python tools/impact.py --run` | only the tests a change can affect, chosen from the graphify code graph |
| `tests/unit/test_logs.py` | log filters, statistics, clearing (in-memory DB) and confidence scoring |
| `tests/api/test_insights.py` | search, dashboard, XBRL (offline fixture), second opinion |
| `tests/api/test_tools_api.py`, `tests/api/test_tinkerer_api.py`, `tests/unit/test_pdftools.py` | PDF tools |
| `tests/ui/ui_edit_test.py`, `tests/ui/ui_overview_test.py` | browser flows (Playwright) |
| `.venv/Scripts/python tests/unit/test_ocr_engines.py` | RapidOCR on a scanned Chinese page |
| `tests/ui/shot.py <png> <path> [steps]` | screenshot helper; reports console errors |

Set `MSYS_NO_PATHCONV=1` in Git Bash so `/` is not turned into a Windows path.

## Benchmarks (`bench/`)

`run_all.sh`, `run_engine.py <rules|docling|docling-fast|tatr-fin|tatr-all> <pdf> <out.json>`, `compare.py`, `ocr_compare.py`, `ocr_accuracy.py`. Results are summarised in [PROGRESS.md](../PROGRESS.md).

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| UI does not update after code changes | The server has no auto-reload: `bash scripts/restart_server.sh`. |
| "SEC requires you to identify yourself" | Enter name + e-mail in Pipeline → Settings. |
| IR crawl returns 403 | Site blocks automated browsers → add the PDF links with *Add URL*. |
| Parsing very slow on a large PDF | Each page costs 0.5–1 s; scanned pages cost OCR time. Cancel is instant; the old result stays. |
| Table has no checks | No standard concepts matched (coverage 0) — map a few lines with *Edit → concept* or add patterns to `workbench/finance/concepts.py`. |
| Statement split in two tables | The continuation page has neither a "(continued)" marker nor repeated period columns; set the page's table type in *Table settings* or fix columns with *Edit*. |
