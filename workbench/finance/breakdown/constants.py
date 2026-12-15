"""Thresholds and patterns shared by note-to-statement linking."""

import re


MAIN = {"balance_sheet", "income_statement", "comprehensive_income", "cash_flow", "equity_statement"}
ACCEPT, AMBIGUOUS = 0.58, 0.5                # confidence needed to fold a link / to list alternatives only
STATEMENT_TITLE = re.compile(r"statements?\s+of|balance sheets?|financial position|laporan\s+(?:posisi|laba|arus)|income statements?|cash flows?\s+statements?", re.I)
