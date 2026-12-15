# Plan: 10× — from "parsed pages" to a finance data product

Goal: every PDF becomes **clean, standardised, validated finance data** that merges across years, can be corrected in place,
and can be fetched automatically from a ticker. Output is finance-only (no coordinates), one record per row.

## Pillars and deliverables

| # | Pillar | Deliverable | Where |
|---|---|---|---|
| 1 | **Structured finance JSON** | Per table: `table_id`, statement, units/currency, **column dimensions** (header path L1–L4: group › period › sub-period › basis) and **row hierarchy** (path L1–L4: section › sub-section › line › sub-line, `kind` = section/line/subtotal/total), canonical `concept`, values keyed by period. Exports: *records* (one JSON object per row) and *facts* (tidy long format). | `structure.py`, `/api/docs/{id}/finance.json` |
| 2 | **Standard table IDs** | `ENTITY.STATEMENT[.basis][.note-slug]`, e.g. `TSLA.BS.consolidated`, `TSLA.IS`, `TSLA.CF`, `TSLA.EQ`, `TSLA.NOTE.property-plant-and-equipment`. Same ID across years/languages via title + concept signature. | `concepts.py`, `structure.py` |
| 3 | **Validations** | Within-table: components sum to totals (using the hierarchy), A = L + E, IS identities, change-column arithmetic. Across tables: net income IS↔CF↔equity, cash BS↔CF, retained-earnings roll-forward, EPS. Each check has severity, tolerance, evidence; table quality score. Optional XBRL cross-check for US filers. | `validate.py` |
| 4 | **Master tables across years** | Each filing contributes period-keyed facts (with vintage). Merge by `(entity, table_id, concept/label path, period)`; newest filing wins, restatements keep history. Result: one table with **all periods ever seen**, latest values, provenance per cell. | `consolidate.py`, DB `entities/filings/facts` |
| 5 | **Edit parsed results in place** | Cell/label/header edits, add/delete/merge rows & columns, indent/outdent (hierarchy), change concept/kind/table_id/units; live re-validation; stored as an overlay that survives re-parse; "reset to parsed". | `corrections` table, table editor UI |
| 6 | **Professional UI** | Design tokens and a calmer palette; left navigation (Library · Tables · Entities · Pipeline · Tinkerer); table viewer with collapsible hierarchy, sticky headers, number formatting, validation badges; command palette (Ctrl+K), global search over tables; dashboard. | `static/` |
| 7 | **Auto-ingest from a ticker** | Resolve ticker → company → list public reports (annual/quarterly/interim, results releases, proxy/AGM, presentations) from sources: SEC EDGAR (filings index, XBRL facts), company IR pages (crawl for report PDFs), optional search API. Coverage grid (year × report type) → download what's missing → parse → consolidate. Polite: robots.txt, rate limits, identifying User-Agent. | `ingest/` |
| 8 | **Quality engine** | Escalate low-quality tables to a second engine (Docling fast) only when checks fail; PaddleOCR for CJK and photo-page gating. | later |

## Data model (target)

```
Entity(id, name, ticker, cik, country, fiscal_year_end)
Filing(id, entity, doc_id, report_type, fiscal_year, period_end, language, vintage_ts)
Table(id=table_uid, filing, table_id, statement, title, units, currency, quality, edited)
  Column(period_key, period_end, period_type[FY|Q|H|YTD|instant], header_path[L1..L4])
  Row(row_id, path[L1..L4], level, kind, label, concept, parent_row_id)
  Fact(table_uid, row_id, period_key, value, text, note_ref)
Master(entity, table_id) -> merged facts with (vintage, source filing, restated_from)
Check(table_uid | master, rule, severity, status, detail)
Correction(doc_id, table_signature, op, payload, ts)
```

## Phases (build order)

1. **Structure**: row hierarchy (indent/bold/totals) + column header paths + periods + concept map + table IDs + JSON records/facts + endpoint + UI "Finance" view.
2. **Validate**: rule engine, quality score, badges in UI, report endpoint.
3. **Edit**: table editor with overlay persistence and live re-validation.
4. **Consolidate**: entities/filings, master tables, restatement tracking, Excel/JSON export of masters, UI.
5. **Ingest**: ticker resolver, SEC + IR sources, catalog/coverage grid, background sync, UI.
6. **UI overhaul** (continuous), docs, tests.
7. **Quality engine** extras.

Each phase ends with: tests, a live check on the Tesla (clean) and Pertamina (bilingual) samples, a commit, and a line in `PROGRESS.md`.

## Success metrics

* Tesla 10-K: ≥ 95 % of statement rows get a concept; all within-table checks pass or are explained; every statement table has a stable `table_id`.
* Two consecutive Tesla annual reports merge into one master table per statement with ≥ 3 periods and flagged restatements.
* Pertamina (bilingual): labels and columns correct on the three primary statements.
* Corrections survive "Parse again".
* A ticker (e.g. `TSLA`) yields a populated catalog without manual downloads (subject to network access and source availability).

## Risks

* Row hierarchy from layout is heuristic → corrections UI and validation are the safety net.
* Label matching across years needs synonyms and fuzzy matching → concept dictionary grows from real filings.
* EDGAR primarily serves HTML/XBRL, not PDF → ingest also supports XBRL JSON facts and HTML→PDF rendering for the primary document.
* Web crawling needs network access, politeness and per-site quirks → pluggable sources, strict rate limits, cache.
