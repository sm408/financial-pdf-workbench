"""Add fetched reports to the library workspace, de-duplicating by source."""

import os
import re
import time
import uuid
from workbench.core import db

from .fetch import fetch_pdf


# ----------------------------------------------------------------------------------------------- library
def pipeline_ws():
    """Id of the 'Pipeline' workspace, created on first use."""
    r = db.q("SELECT id FROM workspaces WHERE name='Pipeline'")
    return r[0]["id"] if r else db.ex("INSERT INTO workspaces(name,created) VALUES('Pipeline',?)", (time.time(),))


def add_to_library(item, data):
    """Save downloaded PDF bytes into the library and queue parsing."""
    from workbench.core import jobs
    doc_id = uuid.uuid4().hex
    with open(os.path.join(db.FILES, doc_id + ".pdf"), "wb") as f:
        f.write(data)
    ws = pipeline_ws()
    year = item.get("fiscal_year") or "unknown"
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", f"{item['entity']}_{item['kind']}_{item.get('period_end') or item.get('filed') or year}") + ".pdf"
    taken = {r["filename"].lower() for r in db.q("SELECT filename FROM documents WHERE ws=? AND folder=?", (ws, f"{item['entity']}/{year}"))}
    if name.lower() in taken:
        name = name[:-4] + "_" + doc_id[:6] + ".pdf"
    db.ex("""INSERT INTO documents(id,ws,folder,filename,size,status,engine,created,ocr_lang,entity,entity_src,fiscal_year,period_end,report_type)
             VALUES(?,?,?,?,?,'queued','ingest',?,'eng',?,'ingest',?,?,?)""",
          (doc_id, ws, f"{item['entity']}/{year}", name, len(data), time.time(), item["entity"], item.get("fiscal_year"), item.get("period_end"), item["kind"]))
    db.log(f"Pipeline: added {item['entity']}/{year}/{name} ({len(data) / 1e6:.1f} MB) from {item['source']}", "info", "event", doc_id, ws)
    jobs.enqueue(doc_id)
    return doc_id


def upsert(items):
    """Insert new catalog items, skipping known URLs; returns the number added."""
    new = 0
    for it in items:
        if db.q("SELECT 1 FROM catalog WHERE entity=? AND url=?", (it["entity"], it["url"])):
            continue
        db.ex("""INSERT INTO catalog(entity,kind,fiscal_year,period_end,filed,title,url,source,form,status,found_ts,updated_ts) VALUES(?,?,?,?,?,?,?,?,?,'found',?,?)""",
              (it["entity"], it["kind"], it.get("fiscal_year"), it.get("period_end"), it.get("filed"), it.get("title"), it["url"], it["source"], it.get("form"), time.time(), time.time()))
        new += 1
    return new


def download_one(cid):
    """Download one catalog item, updating its status."""
    row = db.q("SELECT * FROM catalog WHERE id=?", (cid,))[0]
    db.ex("UPDATE catalog SET status='downloading', error=NULL, updated_ts=? WHERE id=?", (time.time(), cid))
    try:
        data = fetch_pdf(row)
        doc_id = add_to_library(row, data)
        db.ex("UPDATE catalog SET status='downloaded', doc_id=?, updated_ts=? WHERE id=?", (doc_id, time.time(), cid))
        return True
    except Exception as e:
        db.ex("UPDATE catalog SET status='failed', error=?, updated_ts=? WHERE id=?", (str(e)[:300], time.time(), cid))
        db.log(f"Pipeline: could not fetch {row['title']}: {e}", "warn", "event")
        return False
