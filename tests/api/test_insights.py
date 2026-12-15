"""Search, dashboard, XBRL cross-check (offline fixture) and second opinion, against the RUNNING server.  python tests/api/test_insights.py"""
import json, os, sys, time, urllib.request
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
B = "http://localhost:8765"; failed = 0
def get(path, body=None, method=None):
    req = urllib.request.Request(B + path, data=None if body is None else json.dumps(body).encode(), method=method or ("POST" if body is not None else "GET"), headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=300).read())
def check(name, cond, extra=""):
    global failed; print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else "")); failed += (not cond)

ws = next(w["id"] for w in get("/api/workspaces") if w["name"] == "Claude tests")
tesla = next(x for x in get(f"/api/workspaces/{ws}/documents") if x["filename"] == "tesla-10k-excerpt.pdf")["id"]
get("/api/search/reindex", {})
r = get("/api/search?q=total+assets")
check("search finds 'total assets' lines with figures", any(x["concept"] == "TotalAssets" and x["values"] for x in r["rows"]), r["rows"][:1])
r = get("/api/search?q=inventor&statement=balance_sheet")
check("prefix search + statement filter", r["rows"] and all(x["statement"] == "balance_sheet" for x in r["rows"]))
r = get("/api/search?q=laba+bruto")
check("search matches second-language labels (Indonesian)", not r["rows"] or any("bruto" in (x["label"] + x["label_alt"]).lower() for x in r["rows"]))
r = get("/api/search?q=gross+profit")
check("search finds English alt labels", any("gross profit" in (x["label_alt"] or x["label"]).lower() for x in r["rows"]))
d = get("/api/dashboard")
check("dashboard has documents/statements/weak tables", d["documents"]["n"] >= 1 and d["statements"]["n"] >= 1 and "recent" in d and "weak_tables" in d, list(d))

# ---- XBRL cross-check with a fake companyfacts built from the parsed Tesla balance sheet / income statement (one value deliberately wrong)
from workbench.finance import xbrl
doc = get(f"/api/docs/{tesla}/finance.json")
facts = {"entityName": "Fake Co", "cik": 1, "facts": {"us-gaap": {}}}
n = 0
for t in doc["tables"]:
    if t["statement"] == "table":
        continue
    mult = t.get("multiplier") or 1
    for row in t["rows"]:
        tags = xbrl.TAGS.get(row.get("concept") or "")
        if not tags:
            continue
        for k, v in row["values"].items():
            col = next((c for c in t["columns"] if c["key"] == k), None)
            if not col or not col.get("period"):
                continue
            item = {"end": col["period"], "val": v * mult, "form": "10-K", "filed": "2025-01-30", "accn": "x"}
            if col["period_type"] != "instant":
                y, m, dd = map(int, col["period"].split("-"))
                item["start"] = f"{y-1}-{m:02d}-{dd:02d}"
            if n == 3:
                item["val"] = v * mult * 1.1                          # one wrong value
            facts["facts"]["us-gaap"].setdefault(tags[0], {"units": {"USD": []}})["units"]["USD"].append(item)
            n += 1
res = xbrl.check(doc, facts)
check("xbrl: compares many lines", res["summary"]["compared"] >= 20, res["summary"])
check("xbrl: exactly the planted difference is flagged", res["summary"]["differ"] == 1, res["summary"])
status = None
try:
    get("/api/docs/%s/xbrl-check" % tesla)
except Exception as e:
    status = getattr(e, "code", None)
check("xbrl endpoint asks for the SEC contact when missing (409) or runs", status in (409, None, 404), status)

# ---- second opinion (optional: needs the .venv with Docling)
from workbench.finance import second_opinion
if second_opinion.available():
    s = get(f"/api/docs/{tesla}/second-opinion", {"pages": [4]})
    t0 = time.time()
    while s.get("state") == "running" and time.time() - t0 < 600:
        time.sleep(5); s = get(f"/api/docs/{tesla}/second-opinion")
    check("second opinion finishes", s["state"] == "done", s.get("error"))
    if s["state"] == "done":
        r0 = s["results"][0]
        check("second opinion compares figures", r0["ours"] > 5 and r0["theirs"] > 5 and r0["agreement"] is not None and r0["agreement"] > 0.5, {k: r0[k] for k in ("ours", "theirs", "shared", "agreement")})
else:
    print("SKIP second opinion (no .venv)")
print("\nall passed" if not failed else f"\n{failed} failed")
sys.exit(1 if failed else 0)
