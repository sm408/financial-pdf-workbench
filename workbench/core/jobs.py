"""Single-worker parse queue. Persistent: documents left queued/parsing are re-queued on startup."""
import json
import os
import posixpath
import queue
import threading
import time
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool

from workbench.core import db
from workbench.parsing import pdf_tools as pdftools
import pymupdf as fitz
from workbench.parsing.pdf_parser import PDF_LOCK, parse_page, parse_pdf

Q = queue.Queue()
WORKERS = int(os.environ.get("PARSE_WORKERS") or max(1, min(4, (os.cpu_count() or 2) - 2)))
_pool = None
SHARED = None
PROGRESS = {}   # doc_id -> {"done": [[a, b], ...], "active": [pages]}  (in-memory, only while parsing)


def _ranges(pages):
    out = []
    for p in sorted(pages):
        if out and p == out[-1][1] + 1:
            out[-1][1] = p
        else:
            out.append([p, p])
    return out


def kill_pool():
    """Stop the worker processes right now (used on cancel: a running chunk can't be interrupted any other way)."""
    global _pool
    if _pool is not None:
        procs = list(getattr(_pool, "_processes", {}).values())
        _pool.shutdown(wait=False, cancel_futures=True)
        for pr in procs:
            try:
                pr.terminate()
            except Exception:
                pass
        _pool = None


def pool():
    """Shared worker processes (created on first use so short sessions don't pay for them)."""
    global _pool, SHARED
    if _pool is None and WORKERS > 1:
        from workbench.parsing import pdf_parser as _p
        SHARED = SHARED or _p.make_shared()
        _pool = ProcessPoolExecutor(max_workers=WORKERS, initializer=_p.worker_init, initargs=(SHARED,))
    return _pool
CANCEL = set()


class Cancelled(Exception):
    """Raised inside a parse job when the user cancels it."""
    pass


def overrides_for(doc_id):
    """{page: layout spec} the user drew for this document; applied on every (re-)parse."""
    return {r["page"]: json.loads(r["spec"]) for r in db.q("SELECT page, spec FROM layout_overrides WHERE doc=?", (doc_id,))}


def reparse_pages(doc_id, pages):
    """Re-parse just these pages (with the user's layouts) and splice them into the stored result. Fast: runs in the caller's thread."""
    from workbench.finance import financial
    rows = db.q("SELECT * FROM documents WHERE id=?", (doc_id,))
    path = os.path.join(db.RESULTS, doc_id + ".json")
    if not rows or not os.path.exists(path):
        raise ValueError("document has no parsed result yet")
    with open(path, encoding="utf-8") as f:
        res = json.load(f)
    lang_ = (res.get("meta", {}).get("language") or {}).get("primary")
    ovs, ocr = overrides_for(doc_id), rows[0].get("ocr_lang") or "eng"
    with PDF_LOCK:
        doc = fitz.open(os.path.join(db.FILES, doc_id + ".pdf"))
        for n in sorted(set(pages)):
            if not 1 <= n <= len(doc):
                raise ValueError(f"page {n} is out of range")
            p = parse_page(doc[n - 1], ocr_lang=ocr, override=ovs.get(n))
            p["page"] = n
            for b in p["blocks"]:
                if b["type"] == "table":
                    financial.renumber(b, lang_)
            res["pages"][n - 1] = p
    s = res["stats"]
    for kind in ("table", "image", "text"):
        s[kind + "s"] = sum(b["type"] == kind for p in res["pages"] for b in p["blocks"])
    with open(path, "w", encoding="utf-8") as f:
        json.dump(res, f)
    db.ex("UPDATE documents SET tables=?, images=?, texts=? WHERE id=?", (s["tables"], s["images"], s["texts"], doc_id))
    try:
        from workbench.api import entities as entities_api
        entities_api.index_document(doc_id, res)
    except Exception as e:
        db.log(f"could not index after page re-parse ({e})", "warn", "log", doc_id)
    db.log(f"Re-parsed page{'s' if len(set(pages)) > 1 else ''} {', '.join(map(str, sorted(set(pages))))}", "info", "event", doc_id, rows[0]["ws"])
    return s


def enqueue(doc_id):
    """Queue a document for parsing."""
    Q.put(doc_id)


def cancel(doc_id):
    """Cancel a queued or running parse; returns False if it was not cancellable."""
    d = db.q("SELECT status,ws,filename FROM documents WHERE id=?", (doc_id,))
    if not d or d[0]["status"] not in ("queued", "parsing"):
        return False
    CANCEL.add(doc_id)
    if d[0]["status"] == "queued":
        db.ex("UPDATE documents SET status='cancelled', finished=? WHERE id=?", (time.time(), doc_id))
        db.log(f"Cancelled {d[0]['filename']}", "warn", "event", doc_id, d[0]["ws"])
        CANCEL.discard(doc_id)
    return True


def _run(doc_id):
    rows = db.q("SELECT * FROM documents WHERE id=?", (doc_id,))
    if not rows or rows[0]["status"] != "queued":
        return
    d = rows[0]
    name = posixpath.join(d["folder"], d["filename"])
    with PDF_LOCK:
        locked = pdftools.info(os.path.join(db.FILES, doc_id + ".pdf")).get("needs_password")
    if locked:
        db.ex("UPDATE documents SET status='locked', error='Password required', finished=? WHERE id=?", (time.time(), doc_id))
        db.log(f"{name} is password protected — enter the password to unlock it", "warn", "event", doc_id, d["ws"])
        return
    db.ex("UPDATE documents SET status='parsing', started=?, done_pages=0, error=NULL WHERE id=?", (time.time(), doc_id))
    db.log(f"Parsing started: {name}", "info", "log", doc_id, d["ws"])

    def on_page(done, total):
        if doc_id in CANCEL:
            raise Cancelled()
        db.ex("UPDATE documents SET done_pages=?, pages=? WHERE id=?", (done, total, doc_id))
        if done == 1 or done == total or done % 10 == 0:
            db.log(f"{name}: page {done}/{total}", "debug", "log", doc_id, d["ws"])

    def on_progress(done, active):
        PROGRESS[doc_id] = {"done": _ranges(done), "active": list(active)}

    t0 = time.time()
    try:
        path, lang = os.path.join(db.FILES, doc_id + ".pdf"), d.get("ocr_lang") or "eng"
        try:
            ovs = overrides_for(doc_id)
            res = parse_pdf(path, on_page=on_page, ocr_lang=lang, pool=pool(), workers=WORKERS, shared=SHARED, on_progress=on_progress, overrides=ovs)
        except BrokenProcessPool as e:  # a worker died (e.g. out of memory): rebuild the pool and finish in-process
            import traceback
            kill_pool()
            db.log(f"{name}: worker process crashed ({e!r}; cause: {e.__cause__!r}) — retrying single-process", "warn", "log", doc_id, d["ws"])
            db.log(traceback.format_exc()[-600:], "debug", "log", doc_id, d["ws"])
            res = parse_pdf(path, on_page=on_page, ocr_lang=lang, overrides=overrides_for(doc_id))
        res.update(id=doc_id, filename=d["filename"])
        for p in res["pages"]:
            for n in p["notes"]:
                db.log(f"{name} p{p['page']}: {n}", "warn", "log", doc_id, d["ws"])
        with open(os.path.join(db.RESULTS, doc_id + ".json"), "w", encoding="utf-8") as f:
            json.dump(res, f)
        s = res["stats"]
        try:
            from workbench.api import entities as entities_api
            entities_api.index_document(doc_id, res)
        except Exception as e:  # indexing must never fail a parse
            db.log(f"{name}: could not index entity ({e})", "warn", "log", doc_id, d["ws"])
        db.ex("UPDATE documents SET status='done', pages=?, done_pages=?, tables=?, images=?, texts=?, finished=? WHERE id=?",
              (s["pages"], s["pages"], s["tables"], s["images"], s["texts"], time.time(), doc_id))
        db.log(f"Parsed {name} in {time.time() - t0:.1f}s ({s['pages'] / max(time.time() - t0, 0.01):.1f} pages/s"
               f"{f', {WORKERS} workers' if s['pages'] >= 8 and WORKERS > 1 else ''}): {s['pages']} pages, {s['tables']} tables, "
               f"{s['images']} images, {s['texts']} text blocks", "info", "event", doc_id, d["ws"])
    except Cancelled:
        kill_pool()   # workers are mid-chunk; stop them now rather than waiting for the chunk to finish
        db.ex("UPDATE documents SET status='cancelled', finished=? WHERE id=?", (time.time(), doc_id))
        db.log(f"Cancelled {name}", "warn", "event", doc_id, d["ws"])
    except Exception as e:
        db.ex("UPDATE documents SET status='failed', error=?, finished=? WHERE id=?", (str(e)[:500], time.time(), doc_id))
        db.log(f"Failed {name}: {e}", "error", "event", doc_id, d["ws"])
    finally:
        CANCEL.discard(doc_id)
        PROGRESS.pop(doc_id, None)


def _worker():
    while True:
        doc_id = Q.get()
        try:
            _run(doc_id)
        except Exception as e:  # never let the worker die
            db.log(f"Worker error: {e}", "error")


def start():
    # anything that was mid-parse when the server stopped goes back in the queue
    """Start the parse worker; re-queues documents interrupted by a restart."""
    db.ex("UPDATE documents SET status='queued', done_pages=0 WHERE status='parsing'")
    for r in db.q("SELECT id FROM documents WHERE status='queued' ORDER BY created"):
        enqueue(r["id"])
    threading.Thread(target=_worker, daemon=True, name="parse-worker").start()
    db.log("Server started", "info")
