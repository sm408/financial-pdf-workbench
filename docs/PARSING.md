# Parsing

## Page level

1. Text layer present → read words with positions. Otherwise OCR (Tesseract; RapidOCR for CJK when installed) → a searchable one-page PDF that is parsed the same way.
2. Regions: heading / text / header_footer / table / image, with bounding boxes.
3. Tables: PyMuPDF's detector proposes grids (ruled "lines" strategy, or text alignment); the **statement builder** then rebuilds the columns from the words themselves, because detector columns are unreliable on financial statements.

## Statement builder (`parser._numeric_layout`)

* **Label limit**: left edge of the first figure column; everything left is label.
* **Figure clustering** by the edge that is stable (right edge for right-aligned numbers) → columns; `$`, `%`, `)` fold into their figure.
* **Rows**: PyMuPDF row bands normally. If a band carries two or more printed figure lines (no row rules), rows are rebuilt from the *lines* (`_line_rows`): a figure line is a row; label-only lines directly above it join it when they continue it (next line starts lower-case, previous ends in a connector such as *dan / of / and*, or ends with `/`); consecutive bold upper-case heading lines form one heading; text only on the right (the second-language label) attaches to the figure line below.
* **Headers**: header words above the first figure row are grouped into leaf phrases (one per column), spanning phrases ("Year Ended December 31,") and run-centred phrases; each column gets a path of up to 4 header levels (`header_paths`). The page's own title block (company, statement title, "(continued)", units line) is stripped later in `structure.clean_pieces`.
* **Text columns** (notes, second-language labels) are clustered by whichever edge gives fewer columns (right-aligned English labels have ragged left edges).
* **Row styles**: label indent and bold per row → hierarchy levels 1–4.
* **Units, currency, statement type** from the title block and nearby text (`workbench/finance/financial.py`).

## Structure level (`structure.build_table`)

* Column headers → periods (`FY2024`, `Q2-2024`, ISO date for balance-sheet instants, `2024-vs-2023:abs|pct` for change columns). Columns without a date are *attributes* (Notes) — except in equity statements, where they are **components** (`c:<slug>`).
* A column of short note references (`2g`, `44b`, `27`) is always the **Notes** attribute, whatever its header.
* A trailing text column is the **second-language label** (`label_alt`); concept matching sees `label / label_alt`.
* **Wrapped labels** that survived (`Saldo per 1 Januari 2025/` + `31 Desember 2024`, `LIABILITAS JANGKA` + `PENDEK`) are merged.
* **Bilingual parent header**: a phrase printed once above several period columns is attached to all of them.
* **Levels** from indent + bold; totals re-parented when they equal the lines of a shallower ancestor (cash-flow totals share the indent of their lines); an unlabeled figure line that equals the lines above it is a **Subtotal**.
* **Wide equity statements**: right-aligned figures fall into other grid columns than their wrapped headings. The k-th figure of each row is paired with the k-th heading group (`_pack_equity`).

## Document level

* **Continuation merge** (`merge_continuations`): `(continued)` / `(lanjutan)` pages, or an untitled page whose columns repeat an *open* balance sheet's (no "total liabilities and equity" yet), are appended to the statement they continue; a repeated top row is dropped; concepts are recomputed under the statement's type. Table `pages` lists all pages.
* **Basis**: `consolidated` (default) or `parent` — from the table title, or from the report section ("50. FINANCIAL INFORMATION OF THE PARENT …") until the next numbered section. Parent statements get ids like `ENTITY.CF.parent`.
* **Stray statements** are demoted to ordinary tables: statement-titled tables without figure columns, or second hits of the same statement whose title is not a statement title (notes such as "activities that do not affect cash flows").

## Merged cells and multi-column labels

Presentation slides and fact sheets mix ruled grids, merged cells and centred figures. The parser repairs the common cases (`pdf_parser/cells.py`, `pdf_parser/rows.py`):

* **Split columns** - a header that spans two grid columns, or figures whose "(negative)" brackets hang outside the column edge, cluster into two columns with the same header and complementary cells. They are merged back into one (`_merge_split_columns`).
* **Wrapped labels** - the tail of a label printed on the next line ("... Construction and" / "misc.") is joined to the row above (`_merge_wrapped_labels`); `o/w ...` and `of which ...` rows are never joined.
* **Several text columns before the figures** (Country | Name | Description | 42.8 ...) - the ruled column edges split the label area into separate columns; the widest becomes the row label (`_label_spans`). The header comes from the ruled header row because its two-baseline text confuses line-based row building (`_grid_header`).
* **Vertically merged cells** - rows between two horizontal rules (solid or dotted) are one record (`_fill_bands`): figures printed on a line of their own move to the label line, a continuation line "(Nantes Atlantique, ...)" rejoins its label, a spanning value (a country, a centred "Concession") is copied to every row of the band - but a value that sits on a record's own line ("n.a.") never is.
* **Year ranges** such as `2026 to 2030` stay one cell.

* **Stacked multi-row headers** in gridded tables ("Gains or losses" / "related to" / "derecognition") collapse into one header row; the block ends at the first figure row, and a lone section label ends it too unless it is a header word ("Particulars").
* **Wrapped cell text and two-line records** ("No. 60, Zi Gao" under "Lu Zuzi [2021]"; the English name under a Chinese one) are joined to the row above; section headings are never joined.
* **Text-dominated grids** (exhibit indexes, schedules - under 20 % figure cells) use the ruled grid, because rebuilding figure columns from word positions misaligns them.
* **Dot leaders** ("Accounts payable . . . . 1,142") and centred page-title lines inside the grid's box are not content.
* **Label cut-off** follows the first mostly-figure grid column, so long labels do not spill into phantom text columns.
* **Unruled last columns** (a "Total" column outside the cell grid) are included when figures sit just right of the grid.
* **Coloured header bands** mark where a staggered multi-line header ends; header detection skips the first body row and one section line, and treats `H1`, `Q3`, `FY`, `%` and `2026/2025` as header tokens.
* **Double-page spreads** (width at least 1100 pt, nothing printed across the centre) are parsed as two pages, so tables on facing pages are not fused.
* **Side-by-side panels** of one list ("Sr. No. | Name | ... Sr. No. | Name | ...") are stacked into a single table when the first header cell repeats.

Tools for this area: `tools/table_audit.py` (rank pages by defect pattern, re-parse only those), `tools/show_table.py <doc> <page>` (print the parse and save the page image), `tools/make_table_fixtures.py` + `tests/unit/test_table_golden.py` (one-page golden fixtures), `tools/regress.py` (before/after on the library).

## OCR (images, screenshots, scans)

`parsing/pdf_parser/page.py` prepares the image before Tesseract: it is upscaled to about 300 dpi (long side 3200 px, never downscaled), made grey, contrast-stretched and sharpened,
and **long thin ruling lines are erased** (`_erase_rules`), because Tesseract treats a text line that touches a rule as graphics and drops it (the first row under a header rule).
A second Tesseract pass in block mode (`--psm 6`) only *adds* words the automatic pass missed. Tables on OCR pages are found with PyMuPDF's detectors and, if they find none,
from runs of figure lines (`_tables_from_words`). Finally `ocr_repair.py` fixes one-character figure slips (`4539` for `+539`, a lost thousands comma, `14x` for `1.4x`) only when the
rest of the column clearly shows the pattern, and notes how many cells it changed.

Measure with `python tools/ocr_eval.py` (renders fixtures at screenshot resolution, OCRs them, scores figure and cell accuracy). Reference on six table fixtures at 90 / 130 dpi:
figures 85.6 % / 93.9 % before, 96.0 % / 97.1 % now. Environment switches: `OCR_PREP=none`, `OCR_FILL=0`, `OCR_TARGET_PX`.

## Languages

Negative-number notations (`△`, `▲`, full-width brackets and minus, trailing minus), statement titles, unit lines (百万円, млн, triệu đồng, ...), column dates, half-year / quarter
detection and the total and cash-flow lines the validation checks need live in one module, `workbench/finance/i18n.py`: Japanese, Chinese (simplified and traditional), Korean, German,
French, Spanish, Portuguese, Italian, Dutch, Russian, Polish, Turkish, Indonesian, Vietnamese, Thai and Arabic, next to English. To add or fix a language, extend that module and add a
case to `tests/unit/test_multilingual.py`. Japanese is also tested end to end on a real filing; the other languages are tested on titles, units, dates and labels.

## Confidence

`parsing/pdf_parser/confidence.py` scores each region 0–1 (`conf`, with reasons in `conf_why`), each page (`conf`, `ocr`) and the document (`stats.confidence`, `stats.low_pages`).
Native text = 0.99; OCR text = language-likeness × 0.92; tables = 0.30 row regularity + 0.25 readable figures + 0.25 non-junk cells + 0.20 complete header, ×0.9 for borderless tables and ×0.9 on OCR pages.
Images are unscored. Scores never change the data. Finance tables carry the score as `parse_confidence`. Bump `VERSION` when the formula changes: stored results are re-scored once at startup.

## Known limits

Merged cells are flattened; scanned ruled grids drawn as raster images are not detected as grids (aligned text is); notes-to-accounts tables are text-heavy and parsed generically; equity tables with less than three heading groups are kept as plain tables.
