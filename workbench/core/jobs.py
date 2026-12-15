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
from workbench.parsing.pdf_parser.confidence import LOW, document_confidence, ensure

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
    ensure(res)
    s["confidence"], s["low_pages"] = document_confidence(res["pages"])
    with open(path, "w", encoding="utf-8") as f:
        json.dump(res, f)
    db.ex("UPDATE documents SET tables=?, images=?, texts=?, confidence=? WHERE id=?", (s["tables"], s["images"], s["texts"], s["confidence"], doc_id))
    for n in sorted(set(pages)):
        db.log_many(_page_lines(rows[0]["filename"], res["pages"][n - 1], doc_id, rows[0]["ws"]))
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

    seen_active = set()

    def on_progress(done, active):
        PROGRESS[doc_id] = {"done": _ranges(done), "active": list(active)}
        new = sorted(p for p in active if p not in seen_active)
        if new:   # one 'processing' line per page, the first time a worker picks it up
            seen_active.update(new)
            db.log_many([(f"{name} p{p}: processing page", "debug", doc_id, d["ws"], p, "processing") for p in new])

    def on_result(pg):
        db.log_many(_page_lines(name, pg, doc_id, d["ws"]))

    t0 = time.time()
    try:
        path, lang = os.path.join(db.FILES, doc_id + ".pdf"), d.get("ocr_lang") or "eng"
        try:
            ovs = overrides_for(doc_id)
            res = parse_pdf(path, on_page=on_page, ocr_lang=lang, pool=pool(), workers=WORKERS, shared=SHARED, on_progress=on_progress, overrides=ovs, on_result=on_result)
        except BrokenProcessPool as e:  # a worker died (e.g. out of memory): rebuild the pool and finish in-process
            import traceback
            kill_pool()
            db.log(f"{name}: worker process crashed ({e!r}; cause: {e.__cause__!r}) — retrying single-process", "warn", "log", doc_id, d["ws"])
            db.log(traceback.format_exc()[-600:], "debug", "log", doc_id, d["ws"])
            seen_active.clear()
            res = parse_pdf(path, on_page=on_page, ocr_lang=lang, overrides=overrides_for(doc_id), on_result=on_result)
        res.update(id=doc_id, filename=d["filename"])
        with open(os.path.join(db.RESULTS, doc_id + ".json"), "w", encoding="utf-8") as f:
            json.dump(res, f)
        s = res["stats"]
        try:
            if db.q("SELECT 1 FROM workspaces WHERE id=? AND name='Quick scan'", (d["ws"],)):
                raise LookupError("scratch document")           # Quick-scan pages are not companies: keep them out of Entities and search
            from workbench.api import entities as entities_api
            entities_api.index_document(doc_id, res)
        except LookupError:
            pass
        except Exception as e:  # indexing must never fail a parse
            db.log(f"{name}: could not index entity ({e})", "warn", "log", doc_id, d["ws"])
        db.ex("UPDATE documents SET status='done', pages=?, done_pages=?, tables=?, images=?, texts=?, confidence=?, finished=? WHERE id=?",
              (s["pages"], s["pages"], s["tables"], s["images"], s["texts"], s.get("confidence"), time.time(), doc_id))
        if s.get("confidence") is not None:
            low = s.get("low_pages") or []
            db.log(f"{name}: overall confidence {s['confidence'] * 100:.0f}%" + (f"; review pages {', '.join(map(str, low[:20]))}{' …' if len(low) > 20 else ''}" if low else ""),
                   "warn" if low else "info", "log", doc_id, d["ws"], stage="parsed")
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


def _page_lines(name, pg, doc_id, ws):
    """Per-page log rows (msg, level, doc, ws, page, stage): what was detected on the page and how sure we are."""
    n, out = pg["page"], []
    add = lambda msg, stage, lv="info": out.append((f"{name} p{n}: {msg}", lv, doc_id, ws, n, stage))
    for note in pg.get("notes", []):
        add(note, "ocr", "warn" if "failed" in note else "info")
    bl = pg["blocks"]
    text = [b for b in bl if b["type"] == "text"]
    if text:
        heads = sum(b.get("label") == "heading" for b in text)
        hf = sum(b.get("label") == "header_footer" for b in text)
        add(f"text detected: {len(text)} blocks ({heads} headings, {hf} header/footer), {sum(len(b['text']) for b in text)} characters", "text")
    else:
        add("no text detected", "text", "warn" if pg.get("ocr") else "debug")
    imgs = [b for b in bl if b["type"] == "image"]
    if imgs:
        add(f"image detected: {len(imgs)}", "image")
    for i, b in enumerate((b for b in bl if b["type"] == "table"), 1):
        c = b.get("conf")
        why = f" — {'; '.join(b['conf_why'])}" if b.get("conf_why") else ""
        add(f"table {i} detected: {len(b['rows'])} rows × {len(b['header'])} cols, {b.get('detection', '?')}"
            + (f", confidence {c * 100:.0f}%" if c is not None else "") + why, "table", "warn" if c is not None and c < LOW else "info")
    c = pg.get("conf")
    add(f"parsed" + (f" — confidence {c * 100:.0f}%" if c is not None else "") + (" (low: review this page)" if c is not None and c < LOW else ""),
        "parsed", "warn" if c is not None and c < LOW else "info")
    return out


def _backfill_confidence():
    """Score documents parsed before confidence existed (runs once in the background at startup)."""
    from workbench.parsing.pdf_parser.confidence import VERSION
    if db.q("SELECT value FROM settings WHERE key='conf_version'") == [{"value": str(VERSION)}]:
        return   # already scored with the current formula
    for r in db.q("SELECT id FROM documents WHERE status='done'"):
        try:
            path = os.path.join(db.RESULTS, r["id"] + ".json")
            with open(path, encoding="utf-8") as f:
                res = json.load(f)
            if any(p.get("conf_v") != VERSION for p in res["pages"]):   # persist the scores so served results always carry them
                ensure(res)
                res["stats"]["confidence"], res["stats"]["low_pages"] = document_confidence(res["pages"])
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(res, f)
            conf, _ = document_confidence(res["pages"])
            db.ex("UPDATE documents SET confidence=? WHERE id=?", (conf, r["id"]))
        except Exception:
            pass
    db.ex("INSERT OR REPLACE INTO settings(key,value) VALUES('conf_version',?)", (str(VERSION),))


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
    threading.Thread(target=_backfill_confidence, daemon=True).start()
    for r in db.q("SELECT id FROM documents WHERE status='queued' ORDER BY created"):
        enqueue(r["id"])
    threading.Thread(target=_worker, daemon=True, name="parse-worker").start()
    db.log("Server started", "info")
