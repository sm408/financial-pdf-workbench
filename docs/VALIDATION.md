# Validation

Every table gets `checks[]` and a `quality` block; the document summary counts them. A check is
`{rule, status: pass|fail, severity, table_id, row_id, label, period, expected, actual, diff, detail}`.
Tolerance: `max(1 unit, 0.5 %)` unless noted. A failure means *either* a parsing error *or* a printed inconsistency — look at the page.

## Within a table

| Rule | Holds when |
|---|---|
| `components_sum_to_total` | a total equals the lines under its parent — tried as lines, lines+sub-totals, nested sections, everything below; percentage columns are skipped. Totals that share the indent of their lines are re-parented first. |
| `balance_sheet_balances` | Total assets = Total liabilities and equity (0.05 %). |
| `gross_profit` | Revenue − cost of revenue = gross profit. |
| `operating_income` | Gross profit − operating expenses = operating income. |
| `net_income_after_tax` | Profit before tax − income tax = net income (either sign convention). |
| `cash_flow_net_change` | Operating + investing + financing = net change in cash. |
| `cash_flow_roll` | Beginning cash + net change (+ exchange-rate effect line) = ending cash. |
| `equity_row_adds_up` | Owners' equity + non-controlling interests = total equity on every row (equity statements). |
| `equity_roll_forward` | Opening balance + movements = closing balance for every component. |
| `change_abs`, `change_pct` | change columns equal the difference / percentage of the two periods. |

## Across tables of one document

| Rule | Holds when |
|---|---|
| `net_income_matches_cash_flow` | Net income of the income statement = first line of the cash flow. |
| `cash_end_covers_balance_sheet_cash` | Ending cash in the cash flow ≥ balance-sheet cash (restricted cash may be included). |
| `equity_matches_balance_sheet` | A closing balance of the equity statement's total equals balance-sheet total equity. |

## Against facts

* **XBRL** (`GET /api/docs/{id}/xbrl-check`, US filers): every line with a standard concept is compared with the SEC `companyfacts` value for the same period end (duration length checked). Costs, taxes, interest and dividends are compared by absolute value. Needs your contact in Settings.
* **Second opinion** (`POST /api/docs/{id}/second-opinion`): Docling reads the pages whose checks fail; figures (3+ digits) are compared as multisets; the result lists agreement and figures only one engine read.

## Quality

`score = passed / (passed + failed)` (null when no rule applies) and `concept_coverage` = share of non-section rows mapped to a standard concept. The Overview ranks statements by failed checks.

## Reading a failure

1. Open **Finance → Checks** (or *Verify*): the failing row is highlighted with expected and actual.
2. Compare with the page (Parsed view). Typical causes: a figure missed by the parser, a total re-parented wrongly, units differing between two tables, a printed rounding difference.
3. Fix with **Edit** (set the value, change the level or type of a row). The table is re-validated immediately and the correction is kept on re-parse.
