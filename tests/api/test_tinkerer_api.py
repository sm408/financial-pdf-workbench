"""Tinkerer API against the RUNNING server: stored (unparsed) docs, unlock, edit/save/save-as, merge, split, protect.  python tests/api/test_tinkerer_api.py"""
import json, os, sys, time, urllib.request, urllib.error, uuid
import pymupdf
BASE = "http://localhost:8765"; failed = 0
def call(method, path, body=None, raw=False):
    req = urllib.request.Request(BASE + path, data=None if body is None else json.dumps(body).encode(), method=method, headers={"Content-Type": "application/json"} if body is not None else {})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            out = r.read(); return r.status, (out if raw else json.loads(out or b"null"))
    except urllib.error.HTTPError as e:
        try: return e.code, json.loads(e.read())
        except Exception: return e.code, None
def upload(*pdfs):
    b = uuid.uuid4().hex; body = b""
    for name, data in pdfs:
        body += f'--{b}\r\nContent-Disposition: form-data; name="files"; filename="{name}"\r\nContent-Type: application/pdf\r\n\r\n'.encode() + data + b"\r\n"
    body += f"--{b}--\r\n".encode()
    return json.loads(urllib.request.urlopen(urllib.request.Request(BASE + "/api/tinker/upload", data=body, method="POST", headers={"Content-Type": f"multipart/form-data; boundary={b}"})).read())
def check(name, cond, extra=""):
    global failed; print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else "")); failed += (not cond)
def mk(n, pw=None):
    d = pymupdf.open()
    for i in range(n):
        p = d.new_page(); p.insert_text((72, 100), f"Tinker page #{i + 1}", fontsize=14)
    return d.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=pw, owner_pw="own") if pw else d.tobytes()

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
r = upload((f"t-plain-{RUN}.pdf", mk(5)), (f"t-locked-{RUN}.pdf", mk(3, "s3cret")), (f"t-other-{RUN}.pdf", mk(2)), ("notes.txt", b"hello"))
ids = {c["filename"]: c["id"] for c in r["created"]}
check("uploads stored; non-PDF skipped", len(r["created"]) == 3 and len(r["skipped"]) == 1)
time.sleep(2)
st = lambda i: call("GET", f"/api/docs/{i}")[1]
check("plain PDF is stored, not parsed", st(ids[f"t-plain-{RUN}.pdf"])["status"] == "stored" and st(ids[f"t-plain-{RUN}.pdf"])["tables"] == 0)
check("locked PDF is flagged locked", st(ids[f"t-locked-{RUN}.pdf"])["status"] == "locked")
check("pdfinfo", call("GET", f"/api/docs/{ids[f't-plain-{RUN}.pdf']}/pdfinfo")[1]["pages"] == 5 and call("GET", f"/api/docs/{ids[f't-locked-{RUN}.pdf']}/pdfinfo")[1]["needs_password"])
check("wrong password refused", call("POST", f"/api/docs/{ids[f't-locked-{RUN}.pdf']}/unlock", {"password": "x"})[0] == 403)
check("unlock", call("POST", f"/api/docs/{ids[f't-locked-{RUN}.pdf']}/unlock", {"password": "s3cret"})[0] == 200)
time.sleep(1); check("unlocked doc stays unparsed ('stored')", st(ids[f"t-locked-{RUN}.pdf"])["status"] == "stored")
ops = [{"op": "assemble", "pages": [{"page": 5, "rotate": 90}, {"blank": True, "size": [595, 842]}, {"page": 1, "rotate": 0}, {"page": 1, "rotate": 0}]}]
s, r2 = call("POST", f"/api/docs/{ids[f't-plain-{RUN}.pdf']}/edit", {"ops": ops, "mode": "save_as", "name": f"t-edited-{RUN}"})
check("save-as creates a stored copy", s == 200 and st(r2["id"])["status"] == "stored" and call("GET", f"/api/docs/{r2['id']}/pdfinfo")[1]["pages"] == 4, r2)
s, _ = call("POST", f"/api/docs/{ids[f't-plain-{RUN}.pdf']}/edit", {"ops": [{"op": "delete", "pages": "1-2"}], "mode": "save"})
check("save overwrites the same doc, still unparsed", s == 200 and st(ids[f"t-plain-{RUN}.pdf"])["status"] == "stored" and call("GET", f"/api/docs/{ids[f't-plain-{RUN}.pdf']}/pdfinfo")[1]["pages"] == 3)
v = call("GET", f"/api/docs/{ids[f't-plain-{RUN}.pdf']}/versions")[1]; check("overwrite kept a version", len(v) == 1)
call("POST", f"/api/docs/{ids[f't-plain-{RUN}.pdf']}/revert", {"version": v[0]["id"]}); time.sleep(1)
check("revert restores 5 pages", call("GET", f"/api/docs/{ids[f't-plain-{RUN}.pdf']}/pdfinfo")[1]["pages"] == 5)
s, m = call("POST", "/api/tools/merge", {"doc_ids": [ids[f"t-plain-{RUN}.pdf"], ids[f"t-other-{RUN}.pdf"]], "name": f"t-merged-{RUN}", "page_specs": {ids[f"t-plain-{RUN}.pdf"]: "1-3"}})
check("merge (with a page range) -> stored doc of 3+2 pages", s == 200 and st(m["id"])["status"] == "stored" and call("GET", f"/api/docs/{m['id']}/pdfinfo")[1]["pages"] == 5, m)
s, sp = call("POST", "/api/tools/split", {"doc_id": m["id"], "every": 2}); check("split -> 3 stored parts", s == 200 and len(sp["created"]) == 3 and all(st(c["id"])["status"] == "stored" for c in sp["created"]), sp)
s, pr = call("POST", f"/api/docs/{ids[f't-other-{RUN}.pdf']}/edit", {"ops": [{"op": "metadata", "values": {}}], "mode": "save_as", "protect": "pw9", "name": f"t-protected-{RUN}"})
time.sleep(1); check("protect makes a locked copy", s == 200 and st(pr["id"])["status"] == "locked", pr)
s, dl = call("POST", f"/api/docs/{ids[f't-other-{RUN}.pdf']}/edit", {"ops": [{"op": "reverse"}], "mode": "download"}, raw=True); check("download returns a PDF", s == 200 and dl[:4] == b"%PDF")
check("workbench still lists stored docs without queueing them", not any(d["status"] == "stored" for d in call("GET", "/api/queue")[1]))
print(f"\n{failed} failed" if failed else "\nall passed"); sys.exit(1 if failed else 0)
