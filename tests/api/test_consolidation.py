"""Cross-year consolidation against the RUNNING server, using two generated filings with a known restatement.  python tests/api/test_consolidation.py"""
import json, os, sys, time, urllib.request, urllib.error, uuid
B = "http://localhost:8765"; HERE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fixtures"); failed = 0
def call(method, path, body=None, raw=False):
    req = urllib.request.Request(B + path, data=None if body is None else json.dumps(body).encode(), method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            out = r.read(); return r.status, (out if raw else json.loads(out or b"null"))
    except urllib.error.HTTPError as e:
        try: return e.code, json.loads(e.read())
        except Exception: return e.code, None
def check(name, cond, extra=""):
    global failed; print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else "")); failed += (not cond)
def upload(ws, path, folder):
    b = uuid.uuid4().hex; name = os.path.basename(path)
    body = (f'--{b}\r\nContent-Disposition: form-data; name="paths"\r\n\r\n{folder}/{name}\r\n--{b}\r\nContent-Disposition: form-data; name="files"; filename="{name}"\r\nContent-Type: application/pdf\r\n\r\n').encode() + open(path, "rb").read() + f"\r\n--{b}--\r\n".encode()
    return json.loads(urllib.request.urlopen(urllib.request.Request(f"{B}/api/workspaces/{ws}/upload", data=body, method="POST", headers={"Content-Type": f"multipart/form-data; boundary={b}"})).read())["queued"][0]
ws = next(w["id"] for w in call("GET", "/api/workspaces")[1] if w["name"] == "Claude tests")
for d in call("GET", f"/api/workspaces/{ws}/documents")[1]:
    if d["folder"] == "acme": call("DELETE", f"/api/docs/{d['id']}")
ids = [upload(ws, os.path.join(HERE, "acme", f), "acme") for f in ("acme-fy2023.pdf", "acme-fy2024.pdf")]
for i in ids:
    while call("GET", f"/api/docs/{i}")[1]["status"] not in ("done", "failed"): time.sleep(1)
docs = [call("GET", f"/api/docs/{i}")[1] for i in ids]; key = docs[0]["entity"]
check("both filings parsed and indexed under one entity", all(d["status"] == "done" for d in docs) and docs[0]["entity"] == docs[1]["entity"] and key, [d["entity"] for d in docs])
check("fiscal years detected", [d["fiscal_year"] for d in docs] == [2023, 2024], [d["fiscal_year"] for d in docs])
s, ov = call("GET", f"/api/entities/{key}"); check("entity overview lists both filings + tables", s == 200 and len(ov["filings"]) == 2 and {t["table_key"].split(".")[-1] for t in ov["tables"]} >= {"BS", "IS"}, ov.get("tables"))
IS = next(t["table_key"] for t in ov["tables"] if t["table_key"].endswith(".IS")); BS = next(t["table_key"] for t in ov["tables"] if t["table_key"].endswith(".BS"))
s, m = call("GET", f"/api/entities/{key}/tables/{IS}")
check("income statement: all four periods merged, newest first", [p["key"] for p in m["periods"]] == ["FY2024", "FY2023", "FY2022", "FY2021"], [p["key"] for p in m["periods"]])
rev = next(r for r in m["rows"] if r["concept"] == "Revenue"); c23 = rev["values"]["FY2023"]
check("restated 2023 revenue: newest filing wins, old value kept", c23["v"] == 1010 and c23["restated"] and c23["prior"][0]["v"] == 1000, c23)
check("unrestated figures agree across filings", not rev["values"]["FY2022"].get("restated") and rev["values"]["FY2022"]["v"] == 1050 and rev["values"]["FY2021"]["v"] == 900, rev["values"])
ni = next(r for r in m["rows"] if r["concept"] == "NetIncome"); check("net income across 4 years", [ni["values"][k]["v"] for k in ("FY2024", "FY2023", "FY2022", "FY2021")] == [171, 73, 158, 110], {k: v["v"] for k, v in ni["values"].items()})
check("stats count the restatements", m["stats"]["filings"] == 2 and m["stats"]["restated_cells"] >= 3, m["stats"])
s, b = call("GET", f"/api/entities/{key}/tables/{BS}")
check("balance sheet periods merged (2024, 2023, 2022)", [p["key"] for p in b["periods"]] == ["2024-12-31", "2023-12-31", "2022-12-31"], [p["key"] for p in b["periods"]])
ppe = [r for r in b["rows"] if r["concept"] == "PropertyPlantEquipment"]
check("renamed line merged into ONE row (by concept)", len(ppe) == 1 and set(ppe[0]["values"]) == {"2024-12-31", "2023-12-31", "2022-12-31"}, [r["label"] for r in ppe])
check("new line appears (digital assets) with only the new period", any("Digital" in r["label"] and set(r["values"]) == {"2024-12-31", "2023-12-31"} for r in b["rows"]))
cash = next(r for r in b["rows"] if r["concept"] == "Cash"); check("re-split 2023 cash flagged as restated", cash["values"]["2023-12-31"]["v"] == 325 and cash["values"]["2023-12-31"]["restated"], cash["values"])
s, facts = call("GET", f"/api/entities/{key}/tables/{IS}?format=facts"); check("master facts (tidy)", s == 200 and any(f["restated"] for f in facts))
s, x = call("GET", f"/api/entities/{key}/master.xlsx", raw=True); check("master.xlsx", s == 200 and x[:2] == b"PK")
print(f"\n{failed} failed" if failed else "\nall passed"); sys.exit(1 if failed else 0)
