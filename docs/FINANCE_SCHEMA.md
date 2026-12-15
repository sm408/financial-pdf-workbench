# finance-json/1

`GET /api/docs/{id}/finance.json` (add `?format=facts` for the tidy long format, `?table=<table_id>` for one table, `?raw=1` to ignore user corrections, `?checks=0` to skip validation).

```jsonc
{
  "schema": "finance-json/1",
  "document": { "file", "entity": {"key","name","identifiers"}, "fiscal_year", "period_end", "currency", "scale", "language", "country", "corrections" },
  "tables": [ <table>, … ],
  "summary": { "tables", "statements": {…counts}, "checks": {"pass","fail"} }
}
```

## Table

| Field | Meaning |
|---|---|
| `table_id` | `ENTITY.BS` balance sheet · `.IS` income statement · `.CI` comprehensive income (or combined P&L + OCI) · `.CF` cash flow · `.EQ` equity — optionally `.parent` / `.segment`; further hits get `-2`, `-3`. Other tables: `ENTITY.TBL.<slug>`. |
| `table_key` | id without the duplicate suffix. |
| `statement` | `balance_sheet`, `income_statement`, `comprehensive_income`, `cash_flow`, `equity_statement`, `table`. `statement_hint` keeps the detected type of demoted tables. |
| `title`, `page`, `pages[]` | Title and the page(s) the table spans (a statement over several pages is one table). |
| `currency`, `units`, `multiplier` | `multiplier` is 1, 1e3, 1e6… — values are as printed; multiply to get absolute amounts. |
| `locale` | `us` (1,234.5) or `eu` (1.234,5) — decided from the figures. |
| `periods[]` | `{key, type, end}` of the value columns. |
| `columns[]` | `{key, header[L1..L4], label, period, period_type, measure}`. |
| `attributes[]` | non-numeric columns, e.g. `attr:notes`. |
| `rows[]` | see below. |
| `checks[]`, `quality` | validation results; `quality = {checks_passed, checks_failed, score, concept_coverage}`. |
| `continued`, `basis`, `edited` | flags. |

### Column keys

* `FY2024`, `Q2-2024`, `H1-2024`, `9M-2024` — durations (`FY2024@2024-06-30` when the fiscal year does not end in December).
* `2024-12-31` — balance-sheet instants.
* `2024-vs-2023:abs`, `2024-vs-2023:pct` — change columns (`measure` = `change` / `pct`).
* `c:<slug>` — **components** of an equity statement (`measure` = `component`).
* `header` holds up to four levels, e.g. `["Untuk Tahun yang Berakhir pada Tanggal 31 Desember/", "For the Year Ended December 31,", "2025"]`.

### Row

```jsonc
{ "row_id": "r12", "row_key": "cash-and-cash-equivalents#1", "level": 2, "path": ["Current assets", "Cash and cash equivalents"],
  "label": "Kas dan setara kas", "label_alt": "Cash and cash equivalents",       // second language, when printed
  "kind": "line",                      // section | line | total
  "concept": "Cash",                   // standard concept or null
  "values": { "2025-12-31": 14613698, "2024-12-31": 15286598 },
  "text": { … non-numeric cells by column }, "attrs": { "notes": "2g,2h,5" },
  "page": 16,                          // only on multi-page tables
  "edited": true, "edits": ["FY2024"], "added": true, "repaired": true, "subtotal": true, "unlabeled": true }
```

* `level` 1–4 is the hierarchy depth from indent and boldness; `path` is the chain of section labels ending with the label (max 4).
* `row_key` is stable across re-parses of the same document and is what corrections refer to.
* Negative numbers are negative (`(1,234)` → `-1234`); "—" and "-" are empty in non-equity tables and `0` where the grid prints zero.

### Facts (`format=facts`)

One object per `(table, row, column)`: `entity, table_id, statement, row_id, concept, label, path, level, kind, period, period_end, period_type, measure, value, currency, units, multiplier, source_file`.

## Corrections

Ordered operations stored per document and replayed after every build: `set_value`, `set_label`, `set_row` (level / kind / concept), `delete_row`, `add_row`, `set_column`, `set_table`, `delete_table`. See [API](API.md#corrections).

## Master tables (`/api/entities/{key}/tables/{table_key}`)

Union of all periods across filings; for a period reported in several filings the **newest filing's** figure is current, a different older figure is kept as `prior` and the cell is marked restated. Rows align by concept, else normalised label + parent, else fuzzy match (≥ 0.86). Scales are converted to the newest filing's multiplier.
