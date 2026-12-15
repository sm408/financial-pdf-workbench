"""End-to-end test of the PDF tools API against a RUNNING server (default http://localhost:8765).

usage: python tests/api/test_tools_api.py [base_url]
Works in a workspace called "Claude tests" so the activity shows up in the workbench (queue / history / logs).
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8765"
HERE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fixtures")
failed = 0


def call(method, path, body=None, raw=False):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(BASE + path, data=data, method=method, headers={"Content-Type": "application/json"} if body is not None else {})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            out = r.read()
            return r.status, (out if raw else json.loads(out or b"null"))
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read())
        except Exception:
            return e.code, None


def upload(ws, path, folder=""):
    b = uuid.uuid4().hex
    name = os.path.basename(path)
    body = b""
    for k, v in (("paths", f"{folder}/{name}" if folder else name), ("ocr_lang", "eng")):
        body += f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    body += f'--{b}\r\nContent-Disposition: form-data; name="files"; filename="{name}"\r\nContent-Type: application/pdf\r\n\r\n'.encode() + open(path, "rb").read() + f"\r\n--{b}--\r\n".encode()
    req = urllib.request.Request(f"{BASE}/api/workspaces/{ws}/upload", data=body, method="POST", headers={"Content-Type": f"multipart/form-data; boundary={b}"})
    return json.loads(urllib.request.urlopen(req, timeout=60).read())["queued"][0]


def wait(doc_id, want=("done", "locked", "failed"), timeout=90):
    t = time.time()
    while time.time() - t < timeout:
        s, d = call("GET", f"/api/docs/{doc_id}")
        if d["status"] in want:
            return d
        time.sleep(0.6)
    raise SystemExit(f"timeout waiting for {doc_id} ({d['status']})")


def check(name, cond, extra=""):
    global failed
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
    failed += (not cond)



RUN = uuid.uuid4().hex[:5]
import atexit
def _cleanup():                                                        # remove what this run created, so the library stays tidy
    try:
        for _w in call("GET", "/api/workspaces")[1]:
            for _d in call("GET", f"/api/workspaces/{_w['id']}/documents")[1]:
                if RUN in _d["filename"] or (_d["folder"] == "tools" and _d["filename"] in ("locked.pdf", "sample.pdf")):
                    call("DELETE", f"/api/docs/{_d['id']}")
    except Exception:
        pass
atexit.register(_cleanup)                                          # unique names: earlier runs leave documents behind
s, wss = call("GET", "/api/workspaces")
ws = next((w["id"] for w in wss if w["name"] == "Claude tests"), None) or call("POST", "/api/workspaces", {"name": "Claude tests"})[1]["id"]

# 1. password-protected upload waits as 'locked'
lid = upload(ws, os.path.join(HERE, "locked.pdf"), "tools")
d = wait(lid)
check("locked PDF is held as 'locked', not failed", d["status"] == "locked", d["status"])
check("editing a locked doc is refused with 423", call("POST", f"/api/docs/{lid}/edit", {"ops": [{"op": "reverse"}], "mode": "download"})[0] == 423)
check("wrong password -> 403", call("POST", f"/api/docs/{lid}/unlock", {"password": "nope"})[0] == 403)
s, r = call("POST", f"/api/docs/{lid}/unlock", {"password": "s3cret"})
check("right password unlocks", s == 200 and r.get("had_password"), r)
d = wait(lid, ("done", "failed"))
check("unlocked document parses (5 pages)", d["status"] == "done" and d["pages"] == 5, d)
s, v = call("GET", f"/api/docs/{lid}/versions")
check("the locked original is kept as a version", s == 200 and len(v) == 1 and "password" in v[0]["note"], v)

# 2. page info, edit -> download / save-as / save
s, pages = call("GET", f"/api/docs/{lid}/pages")
check("page info (printed numbers)", s == 200 and [p["number"] for p in pages] == [3, 1, 2, 5, 4], pages)
s, pdf = call("POST", f"/api/docs/{lid}/edit", {"ops": [{"op": "sort", "by": "number"}], "mode": "download"}, raw=True)
check("download returns a PDF", s == 200 and pdf[:4] == b"%PDF")
s, r = call("POST", f"/api/docs/{lid}/edit", {"ops": [{"op": "sort", "by": "number"}, {"op": "delete", "pages": "5"}], "mode": "save_as", "name": f"sorted subset {RUN}"})
check("save-as creates a new document", s == 200 and r["filename"] == f"sorted subset {RUN}.pdf", r)
nd = wait(r["id"])
check("save-as document parsed with 4 pages", nd["pages"] == 4 and nd["status"] == "done", nd)
_, orig = call("GET", f"/api/docs/{lid}")
check("save-as leaves the original untouched", orig["pages"] == 5)
s, r = call("POST", f"/api/docs/{lid}/edit", {"ops": [{"op": "delete", "pages": "1-2"}], "mode": "save"})
check("save overwrites the same document", s == 200 and r["id"] == lid, r)
d = wait(lid)
check("overwritten document re-parsed with 3 pages", d["pages"] == 3, d)
s, v = call("GET", f"/api/docs/{lid}/versions")
check("overwrite keeps a restorable version", len(v) == 2, v)
s, _ = call("POST", f"/api/docs/{lid}/revert", {"version": v[0]["id"]})  # newest version = the file as it was before the overwrite
d = wait(lid)
check("revert restores the previous file (5 pages)", s == 200 and d["pages"] == 5, d)

# 3. merge + split
other = upload(ws, os.path.join(HERE, "sample.pdf"), "tools")
wait(other)
s, r = call("POST", "/api/tools/merge", {"doc_ids": [lid, other], "name": f"merged bundle {RUN}"})
check("merge creates a document", s == 200 and r["filename"] == f"merged bundle {RUN}.pdf", r)
md = wait(r["id"])
check("merged document has 5 + 1 pages", md["pages"] == 6, md)
s, r = call("POST", "/api/tools/split", {"doc_id": md["id"], "every": 2})
check("split creates one document per part", s == 200 and len(r["created"]) == 3, r)
for c in r["created"]:
    wait(c["id"])
s, r = call("POST", "/api/tools/merge", {"doc_ids": [lid]})
check("merge needs two documents", s == 400)
s, r = call("POST", f"/api/docs/{lid}/edit", {"ops": [{"op": "delete", "pages": "99"}], "mode": "download"})
check("bad page spec -> 400", s == 400, r)

print(f"\n{failed} failed" if failed else "\nall passed")
sys.exit(1 if failed else 0)
