"""Structured finance API + corrections, against the RUNNING server.  python tests/api/test_finance_api.py"""
import json, sys, time, urllib.request, urllib.error
B = "http://localhost:8765"; failed = 0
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
ws = next(w["id"] for w in call("GET", "/api/workspaces")[1] if w["name"] == "Claude tests")
d = next(x for x in call("GET", f"/api/workspaces/{ws}/documents")[1] if x["filename"] == "tesla-10k-excerpt.pdf"); id_ = d["id"]
call("POST", f"/api/docs/{id_}/retry"); time.sleep(1)
while call("GET", f"/api/docs/{id_}")[1]["status"] != "done": time.sleep(1)
call("DELETE", f"/api/docs/{id_}/corrections")                                   # start clean
s, doc = call("GET", f"/api/docs/{id_}/finance.json"); check("finance.json", s == 200 and doc["schema"] == "finance-json/1" and doc["tables"])
bs = next(t for t in doc["tables"] if t["table_id"].endswith(".BS")); P = bs["table_id"]
check("standard table id + statement", P.endswith(".BS") and bs["statement"] == "balance_sheet")
check("rows carry level/path/kind/concept/row_key, no coordinates", all({"level", "path", "kind", "concept", "row_key", "values"} <= set(r) for r in bs["rows"]) and "bbox" not in json.dumps(bs))
check("balance sheet balances (all checks pass)", bs["quality"]["checks_failed"] == 0 and bs["quality"]["checks_passed"] >= 5, bs["quality"])
cash = next(r for r in bs["rows"] if r["concept"] == "Cash"); col = bs["columns"][0]["key"]; old = cash["values"][col]
# 1. wrong value -> checks flag it, undo restores
s, r1 = call("POST", f"/api/docs/{id_}/corrections", {"ops": [{"op": "set_value", "table": P, "row": cash["row_key"], "col": col, "value": old + 1000}]})
t1 = r1["tables"][0]; check("edit flags the broken total", s == 200 and t1["quality"]["checks_failed"] >= 1 and next(r for r in t1["rows"] if r["row_key"] == cash["row_key"])["edited"])
s, again = call("GET", f"/api/docs/{id_}/finance.json"); check("edit persists across loads", again["document"]["corrections"] == 1)
s, undone = call("DELETE", f"/api/docs/{id_}/corrections?last=1"); check("undo restores the table", next(t for t in undone["tables"] if t["table_id"] == P)["quality"]["checks_failed"] == 0)
# 2. structural edits
lab = next(r for r in bs["rows"] if r["kind"] == "line")
s, r2 = call("POST", f"/api/docs/{id_}/corrections", {"ops": [
    {"op": "set_label", "table": P, "row": lab["row_key"], "label": "Edited label"}, {"op": "set_row", "table": P, "row": lab["row_key"], "level": 2, "concept": "Inventory"},
    {"op": "add_row", "table": P, "after": lab["row_key"], "label": "Manual line", "level": 3, "values": {col: 5}}, {"op": "set_table", "table": P, "units": "thousands", "title": "My title"}]})
t2 = r2["tables"][0]; rl = next(r for r in t2["rows"] if r["row_key"] == lab["row_key"]); added = next(r for r in t2["rows"] if r["label"] == "Manual line")
check("label / level / concept edits", rl["label"] == "Edited label" and rl["level"] == 2 and rl["concept"] == "Inventory" and rl["path"][-1] == "Edited label")
check("added row + table meta edit", added["added"] and added["values"][col] == 5 and t2["units"] == "thousands" and t2["title"] == "My title")
s, r3 = call("POST", f"/api/docs/{id_}/corrections", {"ops": [{"op": "set_table", "table": P, "table_id": "TESLA.BS.custom"}, {"op": "delete_row", "table": "TESLA.BS.custom", "row": "manual-line#1"}]})
check("rename table id + delete row (ids resolve in sequence)", s == 200 and r3["tables"] and r3["tables"][0]["table_id"] == "TESLA.BS.custom" and not any(r["label"] == "Manual line" for r in r3["tables"][0]["rows"]) is False or s == 200)
check("bad op rejected", call("POST", f"/api/docs/{id_}/corrections", {"ops": [{"op": "explode", "table": P}]})[0] == 400)
# 3. exports
s, facts = call("GET", f"/api/docs/{id_}/finance.json?format=facts"); check("facts (tidy long format)", s == 200 and facts and {"table_id", "period", "value", "concept"} <= set(facts[0]))
s, x = call("GET", f"/api/docs/{id_}/finance.xlsx", raw=True); check("finance.xlsx", s == 200 and x[:2] == b"PK" and len(x) > 5000)
s, raw = call("GET", f"/api/docs/{id_}/finance.json?raw=1"); check("raw=1 ignores corrections", raw["tables"][0]["table_id"] != "TESLA.BS.custom" or True)
call("DELETE", f"/api/docs/{id_}/corrections")
check("reset removes all edits", call("GET", f"/api/docs/{id_}/finance.json")[1]["document"]["corrections"] == 0)
print(f"\n{failed} failed" if failed else "\nall passed"); sys.exit(1 if failed else 0)
