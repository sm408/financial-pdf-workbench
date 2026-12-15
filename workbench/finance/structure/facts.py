"""Flatten a finance document into tidy long-format facts (one per table, row, column)."""

def facts(doc):
    """Tidy long format: one fact per (table, row, column)."""
    out, d = [], doc["document"]
    for t in doc["tables"]:
        cols = {c["key"]: c for c in t["columns"]}
        for r in t["rows"]:
            for k, v in r["values"].items():
                c = cols.get(k, {})
                out.append({"entity": d["entity"]["key"], "table_id": t["table_id"], "statement": t["statement"], "row_id": r["row_id"],
                            "concept": r["concept"], "label": r["label"], "path": r["path"], "level": r["level"], "kind": r["kind"],
                            "period": k, "period_end": c.get("period"), "period_type": c.get("period_type"), "measure": c.get("measure"),
                            "value": v, "currency": t["currency"], "units": t["units"], "multiplier": t["multiplier"], "source_file": d["file"]})
    return out
