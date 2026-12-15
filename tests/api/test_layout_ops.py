"""Manual table surgery: merge / unmerge / split tables, delete or merge columns and rows, draw a page layout and re-parse it.
Runs against the RUNNING server.  python tests/api/test_layout_ops.py"""
import json, sys, time, urllib.request, urllib.error
B = "http://localhost:8765"; failed = 0
def call(method, path, body=None):
    req = urllib.request.Request(B + path, data=None if body is None else json.dumps(body).encode(), method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        try: return e.code, json.loads(e.read())
        except Exception: return e.code, None
def check(name, cond, extra=""):
    global failed; print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else "")); failed += (not cond)

ws = next(w["id"] for w in call("GET", "/api/workspaces")[1] if w["name"] == "Claude tests")
docs = call("GET", f"/api/workspaces/{ws}/documents")[1]
tesla = next(x for x in docs if x["filename"] == "tesla-10k-excerpt.pdf")["id"]
fin = lambda: call("GET", f"/api/docs/{tesla}/finance.json")[1]
tab = lambda d, i: next((t for t in d["tables"] if t["table_id"] == i), None)
call("DELETE", f"/api/docs/{tesla}/corrections")
d0 = fin(); bs = tab(d0, "TESLA.BS"); n_tables = len(d0["tables"])

# ---- merge two unrelated tables, then undo
other = next(t for t in d0["tables"] if t["table_id"] != "TESLA.BS" and t["page"] != bs["page"] and t["columns"])
s, r = call("POST", f"/api/docs/{tesla}/corrections", {"ops": [{"op": "merge_tables", "table": "TESLA.BS", "tables": [other["table_id"]]}]})
d1 = fin()
check("merge_tables joins the other table into the first", s == 200 and r.get("reload") and len(d1["tables"]) == n_tables - 1 and tab(d1, other["table_id"]) is None)
m = tab(d1, "TESLA.BS")
check("merged table lists both pages and records a manual merge", len(m["pages"]) == 2 and m["merges"][0]["reason"] == "manual", m.get("merges"))
check("rows of the merged table remember their page", {r.get("page") for r in m["rows"]} >= {other["page"]})
s, r = call("POST", f"/api/docs/{tesla}/corrections", {"ops": [{"op": "unmerge_table", "table": "TESLA.BS", "page": other["page"]}]})
d2 = fin()
check("unmerge_table splits it again", len(d2["tables"]) == n_tables and len(tab(d2, "TESLA.BS")["rows"]) == len(bs["rows"]), [t["table_id"] for t in d2["tables"]][:5])
call("DELETE", f"/api/docs/{tesla}/corrections")

# ---- split a table at a row
mid = bs["rows"][len(bs["rows"]) // 2]
s, r = call("POST", f"/api/docs/{tesla}/corrections", {"ops": [{"op": "split_table", "table": "TESLA.BS", "row": mid["row_key"]}]})
d3 = fin()
check("split_table cuts a table in two", len(d3["tables"]) == n_tables + 1 and len(tab(d3, "TESLA.BS")["rows"]) == len(bs["rows"]) // 2)
call("DELETE", f"/api/docs/{tesla}/corrections")

# ---- columns and rows
col = bs["columns"][-1]["key"]
call("POST", f"/api/docs/{tesla}/corrections", {"ops": [{"op": "delete_column", "table": "TESLA.BS", "col": col}]})
b = tab(fin(), "TESLA.BS")
check("delete_column removes the column and its values", all(c["key"] != col for c in b["columns"]) and all(col not in r["values"] for r in b["rows"]))
call("DELETE", f"/api/docs/{tesla}/corrections")
a, c = bs["rows"][1], bs["rows"][2]
call("POST", f"/api/docs/{tesla}/corrections", {"ops": [{"op": "merge_rows", "table": "TESLA.BS", "rows": [a["row_key"], c["row_key"]]}]})
b = tab(fin(), "TESLA.BS")
check("merge_rows joins two rows", len(b["rows"]) == len(bs["rows"]) - 1 and b["rows"][1]["label"].startswith(a["label"]))
call("DELETE", f"/api/docs/{tesla}/corrections")

# ---- draw a layout for a page and re-parse it
page = bs["page"]
lay = call("GET", f"/api/docs/{tesla}/layout/{page}")[1]
check("layout endpoint returns the page size and tables with column lines", lay["width"] > 100 and lay["tables"] and len(lay["tables"][0]["cols"]) >= 2, lay["tables"][:1])
t0 = lay["tables"][0]
s, r = call("PUT", f"/api/docs/{tesla}/layout/{page}", {"tables": [{"bbox": t0["bbox"], "cols": t0["cols"], "rows": None}]})
check("saving a layout re-parses the page", s == 200, r)
d4 = fin()
nb = [t for t in d4["tables"] if page in (t.get("pages") or [t["page"]]) and t["statement"] != "table"]
check("the page still yields a structured statement from the drawn grid", nb and len(nb[0]["rows"]) >= 10 and any(r["values"] for r in nb[0]["rows"]), [t["table_id"] for t in d4["tables"]][:6])
lay2 = call("GET", f"/api/docs/{tesla}/layout/{page}")[1]
check("the saved layout is reported as manual", lay2["tables"][0]["manual"])
s, r = call("PUT", f"/api/docs/{tesla}/layout/{page}", {"tables": [{"bbox": t0["bbox"], "delete": True}]})
d5 = fin()
check("deleting the grid turns the table into plain text", s == 200 and not [t for t in d5["tables"] if page in (t.get("pages") or [t["page"]])])
s, r = call("DELETE", f"/api/docs/{tesla}/layout/{page}")
d6 = fin()
check("resetting the layout brings the detected table back", s == 200 and tab(d6, "TESLA.BS") is not None and len(tab(d6, "TESLA.BS")["rows"]) == len(bs["rows"]))
s, r = call("POST", f"/api/docs/{tesla}/reparse-pages", {"pages": [page]})
check("reparse-pages works on selected pages", s == 200 and r["pages"] == [page], r)
s, r = call("POST", f"/api/docs/{tesla}/reparse-pages", {"pages": [9999]})
check("a page out of range is refused", s == 400, r)
print("\nall passed" if not failed else f"\n{failed} failed")
sys.exit(1 if failed else 0)
