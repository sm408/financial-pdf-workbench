"""Whole-document parsing: chunking pages across worker processes and merging results."""

import os
import threading
import pymupdf as fitz
from workbench.finance import financial
from workbench.parsing import meta

from .page import parse_page
from .confidence import document_confidence


PDF_LOCK = threading.RLock()  # PyMuPDF isn't thread-safe: in-process parsing and page rendering take this lock per page
PARALLEL_MIN_PAGES = 8        # below this the process start-up costs more than it saves


MAX_TRACK = 20000   # pages tracked individually in shared memory


def make_shared():
    """Shared memory the workers write to so the server can show exactly which pages are in progress / done."""
    import multiprocessing as mp
    return {"cur": mp.Array("i", 64, lock=False), "done": mp.Array("b", MAX_TRACK, lock=False), "slot": mp.Value("i", 0)}


_SH, _SLOT = None, 0


def worker_init(shared=None):
    """Runs once in each pool process."""
    global _SH, _SLOT
    os.environ["OMP_THREAD_LIMIT"] = "1"  # Tesseract is multi-threaded itself; one thread per worker avoids oversubscription
    _SH = shared
    if shared is not None:
        with shared["slot"].get_lock():
            _SLOT = shared["slot"].value % 64
            shared["slot"].value += 1


def parse_chunk(args):
    """Parse pages [start, end) of a PDF in a worker process. Returns the page dicts (1-based `page`)."""
    path, start, end, ocr_lang = args[:4]
    ovs = args[4] if len(args) > 4 else {}
    doc = fitz.open(path)
    out = []
    for i in range(start, end):
        if _SH is not None:
            _SH["cur"][_SLOT] = i + 1          # the page this worker is on right now
        p = parse_page(doc[i], ocr_lang=ocr_lang, override=ovs.get(i + 1))
        p["page"] = i + 1
        out.append(p)
        if _SH is not None and i < MAX_TRACK:
            _SH["done"][i] = 1
    if _SH is not None:
        _SH["cur"][_SLOT] = 0
    return out


def _chunks(n, workers):
    size = max(2, min(10, -(-n // (workers * 3))))  # ~3 chunks per worker keeps them busy and progress smooth
    return [(i, min(i + size, n)) for i in range(0, n, size)]


def parse_pdf(path, on_page=None, ocr_lang="eng", pool=None, workers=1, shared=None, on_progress=None, overrides=None, on_result=None):
    """Parse every page. on_page(done, total) is called a few times a second (it may raise to abort, e.g. on cancel);
    on_progress(done_pages, active_pages) reports exactly which pages are finished / being worked on;
    on_result(page) receives each finished page dict as soon as it is available (per chunk when parallel).

    With a ProcessPoolExecutor `pool` (and enough pages) chunks of pages are parsed in parallel worker processes.
    """
    with PDF_LOCK:
        doc = fitz.open(path)
        n = len(doc)
        native = dict(doc.metadata or {})
        native["page_count"] = n
        native["page_size"] = [round(doc[0].rect.width), round(doc[0].rect.height)] if n else None
        title = native.get("title") or ""
    pages = []
    if pool is not None and n >= PARALLEL_MIN_PAGES and workers > 1:
        from concurrent.futures import FIRST_COMPLETED, wait
        import ctypes
        if shared is not None:
            ctypes.memset(ctypes.addressof(shared["done"]), 0, MAX_TRACK)
            ctypes.memset(ctypes.addressof(shared["cur"]), 0, 64 * 4)
        pending = {pool.submit(parse_chunk, (path, a, b, ocr_lang, {p: o for p, o in (overrides or {}).items() if a < p <= b})): (a, b) for a, b in _chunks(n, workers)}
        done_pages = 0
        try:
            while pending:
                finished, _ = wait(pending, timeout=0.4, return_when=FIRST_COMPLETED)
                for f in finished:
                    a, b = pending.pop(f)
                    res = f.result()
                    pages += res
                    for pg in (on_result and sorted(res, key=lambda x: x["page"])) or []:
                        on_result(pg)
                    done_pages += b - a
                dn = [i + 1 for i in range(min(n, MAX_TRACK)) if shared["done"][i]] if shared is not None else []
                act = sorted(x for x in shared["cur"] if x) if shared is not None else []
                if on_progress:
                    on_progress(dn, act)
                if on_page:  # also the cancel check: runs every 0.4s, not only when a chunk completes
                    on_page(max(done_pages, len(dn)), n)
        except BaseException:
            for f in pending:
                f.cancel()
            raise
        pages.sort(key=lambda p: p["page"])
    else:
        for i in range(n):
            if on_progress:
                on_progress(list(range(1, i + 1)), [i + 1])
            with PDF_LOCK:
                p = parse_page(doc[i], ocr_lang=ocr_lang, override=(overrides or {}).get(i + 1))
            p["page"] = i + 1
            pages.append(p)
            if on_result:
                on_result(p)
            if on_page:
                on_page(i + 1, n)
    stats = {"pages": n}
    stats["confidence"], stats["low_pages"] = document_confidence(pages)
    for kind in ("table", "image", "text"):
        stats[kind + "s"] = sum(b["type"] == kind for p in pages for b in p["blocks"])
    info = meta.extract(native, pages, os.path.getsize(path))
    lang = (info["language"] or {}).get("primary")
    for p in pages:  # figures are only readable once the document's number format (1.234,5 vs 1,234.5) is known
        for b in p["blocks"]:
            if b["type"] == "table":
                financial.renumber(b, lang)
    return {"stats": stats, "pages": pages, "title": title, "meta": info, "ocr_lang": ocr_lang}
