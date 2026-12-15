"""Re-parse a document on the running server and print what the UI sees every 2 s: pages done / in progress, workers.

usage: python -u tools/watch_parse.py <filename> [cancel_after_seconds]
"""
import json
import sys
import time
import urllib.request

import psutil

B = "http://localhost:8765"


def j(path, method="GET"):
    r = urllib.request.urlopen(urllib.request.Request(B + path, method=method), timeout=60)
    return json.loads(r.read() or b"null"), r.headers


name = sys.argv[1]
cancel_after = float(sys.argv[2]) if len(sys.argv) > 2 else None
ws = next(w for w in j("/api/workspaces")[0] if w["name"] == "Claude tests")["id"]
d = next(x for x in j(f"/api/workspaces/{ws}/documents")[0] if x["filename"] == name)
id_ = d["id"]
print(f"{name}: status={d['status']} has_result={d['has_result']}", flush=True)
j(f"/api/docs/{id_}/retry", "POST")
t0, cancelled_at = time.time(), None
pid = next(c.pid for c in psutil.net_connections("tcp") if c.laddr.port == 8765 and c.status == "LISTEN")
while True:
    time.sleep(2)
    x = next(y for y in j(f"/api/workspaces/{ws}/documents")[0] if y["id"] == id_)
    p = x.get("progress") or {}
    kids = psutil.Process(pid).children(recursive=True)
    print(f"t={time.time() - t0:5.0f}s {x['status']:9} {x['done_pages']:3}/{x['pages']} active={p.get('active')} workers={len(kids)} has_result={x['has_result']}", flush=True)
    if cancel_after and not cancelled_at and time.time() - t0 > cancel_after:
        j(f"/api/docs/{id_}/cancel", "POST")
        cancelled_at = time.time()
        print("  >> cancel requested", flush=True)
    if x["status"] not in ("parsing", "queued"):
        if cancelled_at:
            print(f"  >> stopped {time.time() - cancelled_at:.1f}s after the request; worker processes left: {len(psutil.Process(pid).children(recursive=True))}", flush=True)
        r, h = j(f"/api/docs/{id_}/result")
        print(f"old/new result served: {len(r['pages'])} pages, {r['stats']['tables']} tables, stale={h.get('X-Result-Stale')}", flush=True)
        break
