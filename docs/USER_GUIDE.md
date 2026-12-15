# User guide

## 1. Add documents

**Library → Add PDFs / Add folder** (or drop files anywhere). Pick the OCR language for scanned pages. Each document shows a segmented per-page progress bar; **Cancel** stops it at once, **Parse again** re-runs it while keeping the previous result visible until the new one is complete.

Password-protected PDFs are detected and can be unlocked from the document page or in the Tinkerer.

## 2. Read the result

Open a document:

* **Finance** — the structured tables. Left: tables (filter by statement type or text, quality badge per table). Right: the table with hierarchy (indent = level 1–4), header levels, `label / second-language label`, notes, and failed checks marked in red. **Table / JSON / Checks / Verify** switch the view; **Copy** and **JSON** export the table; the document menu exports Excel, `finance.json`, `facts.json`.
* **Parsed** — the page image with labelled regions over it, blocks on the side, per-page navigation.
* **Meta** — entity, fiscal year, period end, currency, scale, language(s), country, addresses, phones.

A statement that runs over several pages is **one** table (`pp 24–25`). Parent-company-only statements get their own ids (`.parent`).

## 3. Fix what is wrong

In Finance click **Edit**, then:

* double-click a number or a label to change it; double-click a column header to rename it ("Year Ended December 31, 2024" re-detects the period);
* hover a row: ⇤ ⇥ change the level, **S/L/T** cycles section / line / total, **concept** maps the line to a standard name, **+** adds a row below, **×** deletes it;
* **Table settings**: title, id, statement type, units, currency.

Every change is a *correction*: it is validated at once, stored on the server, replayed after every re-parse, and can be undone (**Undo**, or all at once). `?raw=1` on the API shows the untouched parse.

## 4. Verify

**Finance → Verify**

* **XBRL cross-check** (US filers) compares every standard line with what the company tagged in its SEC filing. Differences are listed with a *show* link to the row.
* **Second opinion** runs a different table engine (Docling) on the pages whose checks fail and tells you per page how well the figures agree and which figures only one engine read.

## 5. Companies and years

**Entities** groups filings by company (assign or rename the company with the chip at the top of Finance; one key per company, e.g. the ticker). Pick a statement: each period appears once, with the newest filing's figure; a differing older figure is shown as a restatement. Export the master workbook.

## 6. Public reports by ticker

**Pipeline → Settings**: enter your name and e-mail once (SEC requires an identifying contact). **Fetch reports**: type a ticker, choose years and kinds (annual, interim, earnings release, proxy), sources (SEC, an IR page URL) and press *Sync*. Found reports appear in the catalog; downloads are printed to PDF, parsed and added to the library workspace "Pipeline" with entity and report type set. Coverage shows which years and kinds you have. Add any PDF link manually with *Add URL*.

## 7. Search

`Ctrl+K` anywhere: lines (label in either language, figures, table, page), tables, documents and commands. Choosing a line opens the document at that row.

## 8. PDF Tinkerer

`/tinkerer`: drag pages to reorder, rotate, delete, merge several PDFs, split, unlock, protect. **Save** overwrites the document (the old file is kept as a version); **Save as** creates a new document. Versions can be restored.

## Quick scan

Open **Scan** in the top bar. Drop a PDF or an image (or paste a screenshot with Ctrl+V). A single page or an image is scanned immediately; for a PDF, click the page you want
in the thumbnail strip. The page is read with the normal parser (OCR for images and scans, language selectable) and you see the page with its detected regions next to the tables
and the text. If a table is wrong or missing, **Draw / fix areas** opens the layout editor on that page (draw the table area, move / add / delete column and row lines, Apply);
**Rescan** forgets your drawing. **Export** gives Markdown, Excel (one sheet per table), CSV or JSON of the page. Scratch files live in a hidden workspace and are deleted after 7 days.

In the layout editor the blue lines are column boundaries, green lines row boundaries and the dashed box the table area. The default lines are placed in the white gaps between columns
(never through a header); on images and scans they are computed from the OCR text.

## Logs and confidence

**Logs** (tab next to Queue and History) show what the parser found on every page as it works: *processing* → *ocr* → *text* detected → *image* detected → *table* detected → *parsed*.
Filter by level, event type, document, free text and time range (24 h … all time); the line under the filters shows how many entries match and how much space they use.
**Clear…** deletes entries older than N days, or trims the log to the newest N MB (the History tab is kept unless you tick *also History*).

**Parse confidence** says how much to trust the *parsing* of a region (not the numbers' accuracy against the filing, which is what *checks* measure). Scores are heuristics:
native text is 99 %; OCR text is scored from how language-like it is; tables from row/column regularity, readable figures, OCR junk and a complete header.
Below 60 % is **low** (review first), below 80 % **medium**. You see it as a coloured chip on each document in the library, on every region in *Page view*, in the table list of *Statements*
(sort it with **Sort: Lowest parse confidence**), and in the **Review** view, which lists every region with search, type / confidence filters and sorting; click a row to jump to it on the page.

## Keyboard

`Ctrl+K` search · `/` filter documents · `Esc` closes dialogs.

## 9. Fixing tables by hand

Automatic page joining is a heuristic. Every joined table shows **which pages it spans and why** ("the page says (continued)" is safe; "same columns as the statement above" is a guess — check it) with a **Separate** button per page.

* **Merge tables**: tick two or more tables in the list → **Merge N tables** (rows are appended in page order; columns matched by period, else by position). Separate them again with the page chips.
* **Cut a table**: Edit → ✂ on a row cuts the table before it. **⤓** merges a row with the one below (a label split over two lines).
* **Columns**: Edit → hover a column header: **×** deletes it, **⇥** merges it with the next one (a column the layout split in two).
* **Layout** (table header): draws the page image with the table's column lines (blue) and row lines (green). Drag lines, add with *+ Column line* / *+ Row line*, double-click to delete, *Draw table area* for a missed table, *Remove table* to turn a false table back into text, then **Apply & re-parse page**. Only that page is read again; your drawing is kept whenever the document is parsed again. *Reset page* goes back to automatic detection.
* **Re-parse pages**: reads chosen pages again (e.g. `16-18, 22`) without touching the rest.
