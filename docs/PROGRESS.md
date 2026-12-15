# Progress log

Branch `feature/pdf-parser`. Environment: Windows 11, Python 3.14, 6 cores, no GPU, Tesseract with several language packs.
All dates 2026-10-26 unless noted. Test corpus: Tesla 10-K excerpt (13 pp), Tesla FY2024 annual report (144 pp), NYSE OI (136 pp),
LSE RIGD (159 pp), Visa Chinese annual report (40 pp), Pertamina bilingual audited report (402 pp), generated de/fr/zh samples.

## Done

| Area | What | Evidence |
|---|---|---|
| Core app | FastAPI + PyMuPDF; region labelling, tables, OCR; browser workbench | commit `fd9e66d` |
| Statement builder | Rebuild columns from words; `$`/`%` folding; nested headers (leaf stacks, spanning, lone-label, run-centering); in-table headers; text columns | Rules header score 83 % → **100 %**; MD&A table fixed |
| Finance layer | Statement type, units, locale-aware numbers, years; multilingual | `workbench/finance/financial.py` |
| PDF meta | Entity, ids, fiscal year, currency, scale, contacts, country, language (bilingual flag) | de/fr/zh/Tesla verified |
| Server | SQLite library, workspaces, folders, queue, history, logs, versions, **live per-page progress**, instant cancel, old results kept on re-parse, multi-process parsing | 20-page slice: 4 workers, several pages in progress, cancel ≈ 1 s |
| Exports | JSON, Markdown, CSV, **Excel** (one sheet/table, real numbers) | 84-table Tesla workbook |
| Audit | `tools/analyze_xlsx.py` (sums, change columns, balance) | unlabeled values 408 → 2; text-in-number 24 → 2 |
| Tinkerer | `/tinkerer`: page organiser, merge, split, unlock, protect, versions; `pdftools` lib + CLI | 16 + 36 tests pass |
| Benchmarks | Rules vs Docling vs Table Transformer; Tesseract vs PaddleOCR; scaling | `bench/`, numbers below |

## Key measurements

| Engine (13-page 10-K excerpt) | Time | RAM | Numbers recall | Header match |
|---|---|---|---|---|
| Rule-based | 15 s | 349 MB | 98 % | **100 %** (after fixes) |
| Docling fast / accurate | 72 s / 134 s | 1.7 / 1.6 GB | 100 % | 100 % / 99 % |
| Table Transformer fin / all | 36 s / 46 s | 1.05 GB | 91 % / 96 % | 92 % / 93 % |

Parallel parsing ≈ 1.5× (each page ~2.4× slower with 4 workers). OCR: Tesseract ≥ PaddleOCR on clean Latin pages and 4–5× faster;
PaddleOCR reads Chinese without a language pack and rejects photo pages (Tesseract invents text).

## Phases delivered (2026-10-26)

| Phase | What | Evidence |
|---|---|---|
| Structured finance | `finance-json/1`: levels 1-4, header levels 1-4, standard ids and concepts, periods, units, no coordinates | `tests/api/test_finance_api.py` |
| Validation | within-table (sums, balance, gross profit, cash-flow net change and roll, equity row and roll-forward, net income after tax), cross-table (net income, cash, equity), quality score | Tesla 451/451, Pertamina statements 100 % |
| Corrections | edit numbers, labels, levels, types, concepts, columns, table settings; replay after re-parse; undo | `tests/ui/ui_edit_test.py` |
| Consolidation | multi-year master tables, restatements, entity aliases | `tests/api/test_consolidation.py` |
| Ingest | ticker -> SEC / IR / URL catalog -> download -> parse; coverage grid | `tests/unit/test_ingest_unit.py`, fake IR site |
| UI shell | Overview, Library, Entities, Pipeline, Tinkerer, **Ctrl+K search**, Verify tab | `tests/ui/ui_overview_test.py` |
| Bilingual statements | line-based rows for unruled tables, `label_alt`, bilingual parent headers, notes column, wrapped-label merge, parent-company basis | Pertamina BS/CI/CF/EQ all validate |
| Multi-page statements | `(continued)` and untitled follow-on pages merged into one table (`pages`) | BS p16-18, CI p19-21, CF p24-25, EQ p22-23 |
| Wide equity statements | components as columns, k-th figure paired with k-th heading group, roll-forward checks | EQ 36/36 checks |
| Search + overview | FTS5 index of every line (both languages), dashboard numbers | `tests/api/test_insights.py` |
| XBRL cross-check | SEC companyfacts vs parsed lines (US filers) | offline fixture test; live needs SEC contact |
| Second opinion | Docling on pages whose checks fail, figure agreement | `tests/api/test_insights.py` |
| OCR engines | RapidOCR for CJK (optional), Tesseract default | `tests/unit/test_ocr_engines.py` (venv) |
| Docs | README + `docs/` set | this repo |

## Open issues

1. A real EDGAR sync needs the user's contact in Pipeline -> Settings (nothing else is missing; the code path is tested offline).
2. Tesla IR site blocks headless Chromium (403): use SEC or manual URLs.
3. Notes-to-accounts tables (text-heavy) are parsed generically; a few false sum-check alarms remain on rate tables outside the statements.
4. Parent-company statements that follow a numbered note are detected by the section heading; reports with a different layout may need `Table settings`.
5. Auto-reload of uvicorn hangs on Windows -> use `scripts/restart_server.sh`.
