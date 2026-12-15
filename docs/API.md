# API

Base URL `http://localhost:8765`. JSON everywhere; errors are `{"detail": "..."}`. Interactive documentation: `/docs` (OpenAPI at `/openapi.json`).

## Library

| | Endpoint | Notes |
|---|---|---|
| GET/POST | `/api/workspaces` | list / create `{name}` |
| PATCH/DELETE | `/api/workspaces/{id}` | rename / delete |
| GET | `/api/workspaces/{id}/documents` | documents with status, progress, entity, FY |
| POST | `/api/workspaces/{id}/upload` | multipart `files`, `ocr_lang`, folder paths preserved |
| GET | `/api/workspaces/{id}/export.zip` | parsed JSON of the workspace |
| GET | `/api/docs/{id}` | one document row |
| GET | `/api/docs/{id}/result` | full parse result (regions, grids, meta) |
| GET | `/api/docs/{id}/meta` | entity, periods, currency, scale, language, country, contacts |
| GET | `/api/docs/{id}/pdf`, `/page/{n}.png`, `/pages`, `/pdfinfo` | source PDF and page images |
| POST | `/api/docs/{id}/retry` | parse again; the previous result stays until the new one is complete |
| POST | `/api/docs/{id}/cancel` | kills the pool immediately |
| DELETE | `/api/docs/{id}` | delete document, files and index rows |
| PATCH | `/api/docs/{id}/entity` | `{entity}` assign a company (kept on re-parse) |
| POST | `/api/scan/upload` | multipart `file` (PDF or image) + `ocr_lang`: store a scratch copy, returns `{id, pages}` |
| POST | `/api/scan/{id}/scan` | `{page, ocr_lang}`: cut that page into its own scratch document and parse it; poll `/api/docs/{id}` then read `/result` |
| DELETE | `/api/scan/{id}` | remove a scratch document |
| GET | `/api/queue` | queue state with live per-page progress |
| GET | `/api/logs` | log entries; filters `level`, `stage` (processing/ocr/text/image/table/parsed), `doc`, `page`, `q` (text search), `days` (0 = all), `after` (id, for tailing), `limit` |
| GET | `/api/logs/stats` | count, estimated size, time span and per-level / per-stage counts for the same filters |
| POST | `/api/logs/clear` | `{older_than_days?, keep_mb?, include_history?}` delete old entries and/or trim to a size budget (History events are kept unless `include_history`) |
| GET | `/api/docs/{id}/review` | every scored region: filters `q`, `kind`, `band` (low/mid/high), `min_conf`, `max_conf`; `sort` (conf/page/kind), `desc`; plus per-page scores |
| GET | `/api/docs/{id}/export.xlsx` | tables as printed, one sheet per table |

## Structured finance

| | Endpoint | Notes |
|---|---|---|
| GET | `/api/docs/{id}/finance.json` | see [schema](FINANCE_SCHEMA.md); `format=records\|facts`, `table=`, `raw=1`, `checks=0` |
| GET | `/api/docs/{id}/finance.xlsx` | hierarchy, periods, checks, facts |
| GET | `/api/concepts` | standard concept names |

### Corrections

`GET /api/docs/{id}/corrections` · `POST` `{ops: [...]}` (returns the touched tables, rebuilt and re-validated) · `DELETE ?last=1 | ?cid= | (all)`.

```jsonc
{"op":"set_value",  "table":"TSLA.BS", "row":"cash-and-cash-equivalents#1", "col":"2024-12-31", "value": 16398}
{"op":"set_label",  "table":…, "row":…, "label":"Cash"}
{"op":"set_row",    "table":…, "row":…, "level":2, "kind":"line", "concept":"Cash"}
{"op":"add_row",    "table":…, "after":"<row key>", "label":"…", "level":2, "kind":"line", "values":{"FY2024":1}}
{"op":"delete_row", "table":…, "row":…}
{"op":"set_column", "table":…, "col":"FY2024", "header":"Year Ended December 31, 2024"}
{"op":"set_table",  "table":…, "title":…, "statement":"cash_flow", "units":"thousands", "multiplier":1000, "currency":"USD", "table_id":"TSLA.CF"}
{"op":"delete_table","table":…}
```

## Entities and consolidation

`GET /api/entities` · `GET /api/entities/{key}` (filings, tables, coverage) · `GET /api/entities/{key}/tables/{table_key}?format=master` · `GET /api/entities/{key}/master.xlsx[?all=1]` · `POST /api/entities/reindex`.

## Insights

| | Endpoint | Notes |
|---|---|---|
| GET | `/api/search?q=&statement=&entity=&limit=` | `{rows, tables, documents}`; rows carry figures; matches both label languages; prefix search |
| POST | `/api/search/reindex` | rebuild the index from all parsed documents |
| GET | `/api/dashboard` | documents, statements, score, weak tables, recent, catalog counts |
| GET | `/api/docs/{id}/xbrl-check?refresh=` | 409 with a message when the SEC contact is missing |
| POST/GET | `/api/docs/{id}/second-opinion` | POST `{pages?}` starts (default: pages whose checks fail), GET polls `{state, results[]}` |

## Pipeline

`GET/PUT /api/settings` (`sec_user_agent`) · `GET /api/pipeline/resolve?q=` · `POST /api/pipeline/sync` `{ticker, years, kinds, sources:["sec","ir"], site, download, max_items}` · `GET /api/pipeline/jobs|catalog|coverage` · `POST /api/pipeline/catalog/{id}/download` · `DELETE /api/pipeline/catalog/{id}` · `POST /api/pipeline/add-url` `{entity, url}`.

## PDF tools (Tinkerer)

`POST /api/tools/merge`, `/api/tools/split`, `POST /api/tinker/upload`, and per-document `POST /api/docs/{id}/edit` (reorder / rotate / delete pages, save or save-as), `/unlock`, `/revert`, `GET /api/docs/{id}/versions`. The page itself is `GET /tinkerer`.

## Table surgery and layouts

Correction ops (see Corrections): `merge_tables {table, tables:[ids]}`, `unmerge_table {table, page}`, `split_table {table, row}`, `delete_column {table, col}`, `merge_columns {table, cols:[a,b]}`, `merge_rows {table, rows:[k1,k2]}`. Structural ops answer with `{reload: true, tables: [...]}` (all tables).

`GET /api/docs/{id}/layout/{page}` → `{width, height, tables:[{bbox, cols[x], rows[y], manual}], deleted}` · `PUT` `{tables:[{bbox, cols, rows|null}]}` or `{bbox, delete:true}` (saves and re-parses that page) · `DELETE` (reset) · `POST /layout/{page}/guess {bbox}` (detect lines in an area) · `POST /api/docs/{id}/reparse-pages {pages:[…]}`. Layouts are stored in `layout_overrides` and re-applied on every full parse. Tables merged automatically carry `merges: [{page, reason: marker|columns|manual}]`.

## Data-platform export (`/api/v1`)

The parsed library in the three response formats of the target data API. `companyId` is the entity key lower-cased with non-alphanumerics as `_` (`TEST-TSLA` → `test_tsla`). Unknown fields are `null`; nothing is invented.

| Call | Response |
|---|---|
| `GET /api/v1/companies` · `GET /api/v1/companies/{company_id}` | `[ {company record} ]` — `company_id`, `company_name`, `country`, `currency`, `accountingStandards`, … |
| `POST /api/v1/text-blocks` `{companyId, pageNum, pageSize}` | `{pageSize, count, pageNum, totalToSkip, data:[{primary_key, file_page_number, text_block_id, text_level, raw, text_orig, text, text_order, h1, h2, …}]}` |
| `POST /api/v1/metrics` `{pageIndex, pageSize, companyId, granularity, metricIds, toCurrency}` | `{pageIndex, pageSize, totalCount, totalPages, items:[{time_series:{"202412": 122070.0}, metric_id, metric_name, dim_1..6, unit, base_factor, display_power_factor, as_of_date, …}]}` |

* Metrics: one item per statement line; `time_series` keys are `YYYYMM` period ends, values are as printed — multiply by `base_factor` for absolute amounts. The same line in several filings is merged, newest filing wins. `metric_id` is the standard concept (`TotalAssets` → `total_assets`), else the label slug. `granularity` is `year` or `quarter`; `metricIds` filters. Request `pageIndex` is 1-based, response `pageIndex` 0-based.
* `toCurrency` different from the reporting currency → 422 (no FX rates are held).
* Text blocks: reading order across all filings; `h1`/`h2` are the enclosing headings.

### Full downloads (not paged)

| Call | File |
|---|---|
| `GET /api/v1/export/{company_id}/{company\|text-blocks\|metrics}.json` | One format, complete. `metrics` also takes `?granularity=year\|quarter&metricIds=a,b`. |
| `GET /api/v1/export/{company_id}.zip` | `company.json`, `text-blocks.json`, `metrics.json` of one company. |
| `GET /api/v1/export.zip` | A folder per company with those three files. |

In the app: **Data API** page → *Download full …* (current format), *Export all 3 formats (.zip)*, *Export every company (.zip)*. *Download this page* saves only what is on screen. The **Inspect JSON** tab opens any pasted or uploaded JSON (comments, trailing commas and NaN are tolerated; errors show line and column).
