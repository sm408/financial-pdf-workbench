"""Push a large PDF through the RUNNING server and record throughput, server memory and result size.

usage: python tools/bench_large.py <source.pdf> <copies> [base_url]
Builds <copies> concatenated copies of the source, uploads it to the "Claude tests" workspace and samples progress.
"""
import json
import os
import sys
import time
import urllib.request
import uuid

import psutil

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from workbench.parsing import pdf_tools as pdftools

src, copies = sys.argv[1], int(sys.argv[2])
BASE = sys.argv[3] if len(sys.argv) > 3 else "http://localhost:8765"
data = pdftools.merge([src] * copies)
name = f"large-{copies * pdftools.info(src)['pages']}pages.pdf"
print(f"built {name}: {len(data) / 1e6:.1f} MB", flush=True)


def j(path, **kw):
    return json.loads(urllib.request.urlopen(urllib.request.Request(BASE + path, **kw), timeout=60).read())


ws = next(w["id"] for w in j("/api/workspaces") if w["name"] == "Claude tests")
b = uuid.uuid4().hex
body = (f'--{b}\r\nContent-Disposition: form-data; name="paths"\r\n\r\nlarge/{name}\r\n--{b}\r\nContent-Disposition: form-data; name="files"; filename="{name}"\r\n'
        f'Content-Type: application/pdf\r\n\r\n').encode() + data + f"\r\n--{b}--\r\n".encode()
t0 = time.time()
doc_id = j(f"/api/workspaces/{ws}/upload", data=body, method="POST", headers={"Content-Type": f"multipart/form-data; boundary={b}"})["queued"][0]
print(f"uploaded in {time.time() - t0:.1f}s", flush=True)

pid = next(c.pid for c in psutil.net_connections("tcp") if c.laddr.port == 8765 and c.status == "LISTEN")
srv = psutil.Process(pid)
peak, t_start, last = 0, time.time(), None
while True:
    d = j(f"/api/docs/{doc_id}")
    rss = srv.memory_info().rss + sum(c.memory_info().rss for c in srv.children(recursive=True))
    peak = max(peak, rss)
    if d["status"] == "parsing" and (last is None or time.time() - last >= 20):
        el = time.time() - t_start
        print(f"  {d['done_pages']}/{d['pages']} pages  {el:.0f}s  {d['done_pages'] / max(el, 1):.2f} pages/s  server RSS {rss / 1e6:.0f} MB", flush=True)
        last = time.time()
    if d["status"] in ("done", "failed", "cancelled", "locked"):
        break
    time.sleep(2)
el = time.time() - t_start
print(f"\nstatus={d['status']} pages={d['pages']} tables={d['tables']} text blocks={d['texts']}")
print(f"total {el:.0f}s ({el / max(d['pages'], 1):.2f} s/page), server peak RSS {peak / 1e6:.0f} MB")
if d["status"] == "done":
    t = time.time()
    raw = urllib.request.urlopen(f"{BASE}/api/docs/{doc_id}/result", timeout=120).read()
    print(f"result JSON {len(raw) / 1e6:.1f} MB (fetched in {time.time() - t:.1f}s)")
    print("meta:", json.dumps({k: j(f'/api/docs/{doc_id}/meta')[k] for k in ('entity', 'periods')})[:300])
print("DOC", doc_id)
