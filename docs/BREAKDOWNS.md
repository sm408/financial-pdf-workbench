# Supporting breakdowns (main statements)

A line of a **main statement** (BS, IS, CI, CF, EQ) is linked to the **note table** that supports it, e.g. the balance-sheet line *Property, plant and equipment, net* → *Note 7 – Property, plant and equipment* whose `Total` row equals it. The statement keeps its own figure; the breakdown is **folded under** it and every component carries its source (table, page, row). When no supporting table is found nothing is added and the line stays as printed.

## Output contract (`finance-json/1`, additive)

A row of a main statement may carry `supporting`: a list of links (one per basis — consolidated first, parent-company when the line cites a parent note too).

```jsonc
"supporting": [{
  "id": "property-plant-and-equipment-net#1->TSLA.TBL.machinery",   // row_key -> source table_key
  "status": "matched",              // "matched" (folded in the UI) | "ambiguous" (alternatives only, not folded)
  "confidence": 0.93,               // 0..1
  "basis": null,                    // null = same basis as the statement line, "parent" = parent-company figure of the same line
  "method": ["value", "note_ref", "label", "total_row"],   // evidence; "manual" when the user pinned the link
  "shape": "list",                  // "list" (components above a total) | "matrix" (categories as columns) | "single" (one line)
  "source": { "table_id": "...", "table_key": "...", "page": 76, "pages": [76],
              "note": { "ref": "7", "section": null, "title": "Property, Plant and Equipment, Net", "heading": "Note 7 – Property, Plant and Equipment, Net", "page": 76 },
              "total_row_id": "r10", "total_row_label": "Total" },
  "periods": { "2024-12-31": { "statement": 35836, "note": 35836, "column": "2024-12-31", "diff": 0, "ok": true } },   // keyed by the STATEMENT's period keys
  "components": [ { "row_id": "r5", "row_key": "machinery#1", "label": "Machinery, equipment, vehicles and office furniture", "level": 1,
                    "kind": "line", "role": "component",            // component | subtotal | memo (shown, not summed)
                    "values": { "2024-12-31": 40000, "2023-12-31": 36000 },   // keyed by the STATEMENT's period keys
                    "trace": { "table_id": "...", "row_id": "r5", "page": 76 } } ],
  "reconciliation": { "reconciles": true, "by_period": { "2024-12-31": { "sum": 35836, "reported": 35836, "difference": 0 } } },
  "scale": { "statement": 1000000, "note": 1000000, "assumed": false },   // assumed:true when the note table carried no scale and the statement's was used
  "alternatives": [ { "table_id": "...", "table_key": "...", "page": 95, "confidence": 0.41 } ]
}]
```

Values are as printed in the respective table, converted to the **statement's** scale (so components add up to the statement line).

## Corrections

* `{"op":"set_supporting","table":<statement table_id>,"row_key":...,"source":<note table_key>}` pins a link (method `manual`).
* `{"op":"clear_supporting","table":...,"row_key":...}` removes the link and keeps it removed after re-parsing.

## Choosing the main statements

The parser picks, per kind (and basis), the table that looks most like THE statement: a real statement title (not a sentence such as "…were as follows" or an MD&A heading such as "Summary of Cash Flows"), many figure rows, totals, standard line items, a position among the other statements. Big untitled or truncated-title statements (e.g. `FINANCIAL POSITION`) compete too. Statements far from the main cluster, next to parent-company tables, are the parent's.

You can overrule it: **Mark table ▾** in the table header → *Final balance sheet / income statement / comprehensive income / cash flow / equity*, *Supporting note* or *Ignore this table*. A marked table becomes `<ENTITY>.BS` etc., look-alikes of the same kind become ordinary tables, and breakdowns, entities, exports and the Data API are rebuilt from it. *Clear my mark* restores the automatic choice.

Marks are stored as corrections: `{"op":"mark_table","table":<id>,"anchor":{"page","ord","sig"},"as":"BS|IS|CI|CF|EQ|note|ignore"|null}`. The `anchor` (page, position on the page, title signature; every table in `finance.json` has one) is what survives re-parsing, so a mark keeps applying after *Re-parse PDF*.

## PDF crop

Every table carries `crops: [{page, bbox, w, h}]` (page coordinates in points, one entry per page of a multi-page table). **Show PDF crop** in Table view draws that region from the page image beside the parsed figures.
