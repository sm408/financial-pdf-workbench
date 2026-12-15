# Ingest pipeline

`ticker → catalog → download → parse → entity master`

## Sources

| Source | Finds | Notes |
|---|---|---|
| **SEC EDGAR** | 10-K, 10-Q, 20-F, 40-F, annual reports (ARS), proxy (DEF 14A), earnings-release 8-Ks (item 2.02 exhibits) | Needs `SEC_USER_AGENT` / Settings: `Your Name you@example.com`. ≤ 5 requests/s, identifying User-Agent. Filings are HTML: printed to PDF with headless Chromium (Playwright); PDF exhibits are downloaded as they are. |
| **IR page** | PDF links on a company's investor-relations site (depth 2, same domain) | Headless Chromium. Sites that block bots (e.g. 403) cannot be crawled — use *Add URL*. |
| **Manual URL** | any PDF link | Entity is the one you give. |

`resolve` maps a ticker or company name to ticker / CIK / name using SEC's `company_tickers.json` (cached 7 days).

## Catalog

Table `catalog(entity, kind, fiscal_year, period_end, filed, title, url, source, form, status, doc_id, error)`; unique per `(entity, url)`. Status: `found → downloading → parsing → done | error`. `classify()` assigns the kind (annual, interim, earnings-release, proxy, presentation, sustainability, other) from form codes or title/URL words.

Downloaded documents go to the workspace **Pipeline** with `engine='ingest'`, `entity_src='ingest'` (a manual assignment is never overwritten) and the catalog's report type (so an earnings release is not mistaken for an annual report).

## Jobs and coverage

`POST /api/pipeline/sync` starts a job (`ingest_jobs`), one download at a time. `GET /api/pipeline/coverage?entity=` returns, per fiscal year, which kinds are present / missing — the Pipeline page draws it as a grid.

## Politeness and limits

Identifying User-Agent; throttled SEC calls; sequential downloads; no deep crawling; robots-style restraint. The pipeline only fetches **public** documents and never logs in.

## Offline test

`tests/fixtures/fakeir/` is a local fake IR site (4 PDFs, localhost:8799) used by the pipeline tests; `tests/unit/test_ingest_unit.py` covers classification and the contact requirement.
