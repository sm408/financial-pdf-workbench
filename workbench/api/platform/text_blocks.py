"""Extract narrative text blocks (non-table regions) from a parsed document."""

from .helpers import iso, now, oid, slug
from .library import _need, _result


# ----------------------------------------------------------------------------- 2. text blocks
def text_blocks(company_id):
    """Every text block of every document, in reading order, newest filing first."""
    cid, out, order = slug(company_id), [], 0
    created = now()
    for d in _need(company_id):
        res = _result(d)
        fy = d["fiscal_year"]
        end = iso(d["period_end"]) or (iso(f"{fy}-12-31") if fy else None)
        h1 = h2 = None
        h1_size = 0
        for p_no, p in enumerate(res["pages"], 1):
            block_id = None
            for b in p["blocks"]:
                if b["type"] != "text" or not (b.get("text") or "").strip():
                    continue
                txt = b["text"].strip()
                level = "heading" if b.get("label") == "heading" else "body"
                if level == "heading":
                    if h1 is None or (b.get("size") or 0) >= h1_size:
                        h1, h1_size, h2 = txt, b.get("size") or 0, None
                    else:
                        h2 = txt
                    block_id = slug(h1)
                order += 1
                out.append({
                    "primary_key": str(order), "date_last_updated": created, "published_date": end, "reported_date": end,
                    "document_page_number": None, "file_page_number": p_no, "text_block_id": block_id or slug(h1), "text_block_source": None,
                    "text_level": level, "table_id_orig": None, "table_id": None, "note_id": None, "raw": txt, "text_orig": txt, "text": txt,
                    "text_order": order, "process_flag": 1, "resource_id_1_1": f"{cid}_year", "text_level_source": level, "company_id": cid,
                    "accounting_type": None, "id": oid(d["id"], p_no, b.get("id"), order), "version": 1, "created_time": created, "h1": h1, "h2": h2})
    return out
