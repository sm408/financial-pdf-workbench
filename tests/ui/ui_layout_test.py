"""Browser test of table surgery: merge tables, layout editor.  python tests/ui/ui_layout_test.py   (server must be running)"""
import json, sys, urllib.request
from playwright.sync_api import sync_playwright
failed = 0
def check(name, cond, extra=""):
    global failed; print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else "")); failed += (not cond)
B = "http://localhost:8765"
g = lambda p: json.load(urllib.request.urlopen(B + p))
ws = next(w["id"] for w in g("/api/workspaces") if w["name"] == "Claude tests")
tesla = next(x["id"] for x in g(f"/api/workspaces/{ws}/documents") if x["filename"] == "tesla-10k-excerpt.pdf")
urllib.request.urlopen(urllib.request.Request(f"{B}/api/docs/{tesla}/corrections", method="DELETE"))
with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width": 1500, "height": 950})
    ctx.add_init_script(f"try{{localStorage.setItem('ws','{ws}');localStorage.setItem('page','\"library\"');localStorage.setItem('theme','\"dark\"')}}catch(e){{}}")
    page = ctx.new_page(); errs = []
    page.on("pageerror", lambda e: errs.append(str(e)))
    page.on("console", lambda m: errs.append(m.text + " @ " + str(m.location)) if m.type == "error" else None)
    page.goto(B + "/"); page.click('.folder[data-folder="filings"]'); page.get_by_text("tesla-10k-excerpt.pdf").first.click()
    page.click('[data-v="finance"]'); page.wait_for_selector(".fin-t", timeout=20000)
    n0 = page.locator(".fitem").count()
    boxes = page.locator(".fsel"); boxes.nth(0).check(); boxes.nth(1).check()
    check("selecting two tables offers a merge", page.locator('[data-fa="merge-picked"]').count() == 1)
    page.click('[data-fa="merge-picked"]'); page.click("#mOk"); page.wait_for_function(f"document.querySelectorAll('.fitem').length === {n0 - 1}", timeout=10000)
    check("tables were merged into one", page.locator(".fitem").count() == n0 - 1)
    check("the table shows which pages it spans and a Separate button", page.locator(".merge-note").count() == 1 and page.locator('[data-fa="unmerge"]').count() >= 1)
    page.click('[data-fa="unmerge"]'); page.wait_for_function(f"document.querySelectorAll('.fitem').length === {n0}", timeout=10000)
    check("Separate restores the two tables", page.locator(".fitem").count() == n0)
    page.click('[data-fa="layout"]'); page.wait_for_selector(".lay svg", timeout=10000); page.wait_for_selector(".lay svg line.vc", state="attached", timeout=10000)
    cols0 = page.locator(".lay svg line.vc").count()
    check("layout editor draws column lines on the page", cols0 >= 2, cols0)
    page.screenshot(path="logs/shots/layout.png")
    page.click('[data-t="col"]'); box = page.locator(".lay svg").bounding_box(); page.mouse.click(box["x"] + box["width"] * 0.5, box["y"] + box["height"] * 0.4)
    check("clicking adds a column line", page.locator(".lay svg line.vc").count() == cols0 + 1)
    page.click("#lcancel"); page.wait_for_selector(".lay", state="detached")
    check("no JavaScript errors", not errs, "; ".join(errs[:3])); b.close()
print(f"\n{failed} failed" if failed else "\nall passed"); sys.exit(1 if failed else 0)
