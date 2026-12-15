"""Flatten finance tables into a per-period metric list for the platform API."""

import math
import re
from workbench.finance import structure
from workbench.api.finance import corrections_for

from .helpers import ISO2, iso, now, oid, slug, snake, ym
from .library import _need, _result


# ----------------------------------------------------------------------------- 3. metric time series
def _periods(table, granularity):
    """[(period_key, 'YYYYMM', iso end)] of value columns, filtered by granularity (year | quarter | None)."""
    cols = {c["key"]: c for c in table["columns"] if c.get("measure") == "value" and c.get("period")}
    ends = {p["key"]: p.get("end") for p in table.get("periods", [])}
    out = []
    for k, c in cols.items():
        end = ends.get(c["period"]) or ends.get(k) or (c["period"] if re.fullmatch(r"\d{4}-\d{2}-\d{2}", c["period"]) else None)
        if not end:
            continue
        pk = c.get("period_type") or ""
        is_q = bool(re.match(r"(Q\d|H\d|\d+M)", c["period"]))
        if granularity == "year" and is_q or granularity == "quarter" and not is_q and pk != "instant":
            continue
        out.append((k, ym(end), end))
    return out


def metric_items(company_id, granularity=None, metric_ids=None):
    """One item per (table, row); same metric in several filings is merged, the newest filing's figure wins."""
    cid, created = slug(company_id), now()
    merged = {}                                                  # key -> item
    want = {m.lower() for m in metric_ids or []}
    for d in _need(company_id):                                  # newest first -> setdefault keeps the newest value
        doc = structure.build(_result(d), d["entity"], False, corrections_for(d["id"]) or None)
        country = ISO2.get((doc["document"].get("country") or "").lower())
        for t in doc["tables"]:
            if t["statement"] == "table" and not t.get("statement_hint"):
                continue
            per = _periods(t, granularity)
            if not per:
                continue
            tid = re.sub(r"^tbl_", "", slug(t["table_key"].split(".", 1)[-1]) or "") if t["statement"] == "table" else t["statement"]
            cur = (t.get("currency") or doc["document"].get("currency") or "").lower() or None
            mult = int(t.get("multiplier") or 1)
            for r in t["rows"]:
                if r["kind"] == "section" or not r["values"]:
                    continue
                mid = snake(r.get("concept")) or slug(r["label"])
                if not mid or (want and mid not in want and slug(r["label"]) not in want):
                    continue
                parent = r["path"][-2] if r["kind"] == "line" and len(r.get("path", [])) > 1 else None
                key = (t["table_key"].split(".", 1)[-1], mid, slug(parent))
                series = {pk: r["values"].get(k) for k, pk, _ in per}
                if key in merged:
                    m = merged[key]["time_series"]
                    for pk, v in series.items():
                        if m.get(pk) is None and v is not None:
                            m[pk] = v
                    continue
                last = max(e for _, _, e in per)
                merged[key] = {
                    "time_series": dict(sorted(series.items())), "primary_key": None, "date_last_updated": created, "published_date": iso(last),
                    "reported_date": iso(last), "doc_page_num": None, "file_page_num": r.get("page") or t.get("page"), "table_id": tid, "country": country,
                    "geo_1_id": None, "geo_1_name": None, "geo_1_type": None, "geo_2_id": None, "geo_2_name": None, "geo_2_type": None,
                    "dim_3_id": None, "dim_3_name": None, "dim_2_id": None, "dim_2_name": None, "dim_1_id": slug(parent), "dim_1_name": parent,
                    "dim_4_id": None, "dim_4_name": None, "dim_5_id": None, "dim_5_name": None, "dim_6_id": None, "dim_6_name": None,
                    "metric_id": mid, "metric_name": r.get("label_alt") or r["label"], "source_metric_id": slug(r["label"]), "source_metric_name": r["label"],
                    "indentation": r.get("level"), "process_flag": 1, "base_factor": float(mult), "display_power_factor": round(math.log10(mult)) if mult > 0 else 0,
                    "data_frequency": granularity, "aggregation_method": None, "unit": cur, "unit_type": "ccy" if cur else None, "note_id": None,
                    "note_reference": (r.get("attrs") or {}).get("notes"), "cumulative_periods": any(c.get("period_type") == "duration" for c in t["columns"]),
                    "comments": None, "resource_id_1_1": f"{cid}_year", "resource_id_1_2": f"{tid}_{cid}", "extra": None, "company_id": cid,
                    "as_of_date": iso(last), "id": oid(d["id"], t["table_key"], mid, slug(parent)), "version": 1, "created_time": created, "h1": None, "h2": None}
    items = list(merged.values())
    for i, it in enumerate(items, 1):
        it["primary_key"] = str(i)
    return items
