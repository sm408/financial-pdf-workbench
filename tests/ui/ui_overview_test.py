"""Browser test of Overview, the command palette, Verify and the Pipeline page.  python tests/ui/ui_overview_test.py   (server must be running)"""
import json
import sys
import urllib.request

from playwright.sync_api import sync_playwright

failed = 0


def check(name, cond, extra=""):
    global failed
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
    failed += (not cond)


B = "http://localhost:8765"
wss = json.load(urllib.request.urlopen(B + "/api/workspaces"))
ws = next(w["id"] for w in wss if w["name"] == "Claude tests")
tesla = next(x["id"] for x in json.load(urllib.request.urlopen(f"{B}/api/workspaces/{ws}/documents")) if x["filename"] == "tesla-10k-excerpt.pdf")

with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 1500, "height": 950})
    ctx.add_init_script(f"try{{localStorage.setItem('ws','{ws}');localStorage.setItem('theme','\"dark\"');localStorage.setItem('page','\"home\"')}}catch(e){{}}")
    page = ctx.new_page()
    errs = []
    page.on("pageerror", lambda e: errs.append(str(e)))
    page.on("console", lambda m: errs.append(m.text) if m.type == "error" and "409" not in m.text else None)   # 409 = SEC contact missing, expected
    page.goto(B + "/")
    page.wait_for_selector(".kpis .kpi", timeout=15000)
    check("overview shows KPIs and quality by statement", page.locator(".kpi").count() >= 4 and page.locator(".hcard").count() >= 3)
    check("library panes are hidden on the overview", not page.locator(".side").is_visible())

    page.keyboard.press("Control+k")
    page.wait_for_selector(".pal-card", timeout=5000)
    page.fill(".pal input", "total assets")
    page.wait_for_selector(".pal-item .num", timeout=8000)
    check("palette finds statement lines with figures", page.locator(".pal-item").count() >= 2)
    page.keyboard.press("Enter")
    page.wait_for_selector(".fin-t", timeout=25000)
    check("choosing a line opens the Finance view at that table", page.locator(".fin-t").count() == 1)
    page.wait_for_timeout(500)
    check("the line is highlighted", page.locator("tr.flash").count() >= 1 or page.locator(".fitem.sel").count() == 1)

    page.click('[data-fm="verify"]')
    page.wait_for_selector(".verify", timeout=5000)
    check("verify tab offers XBRL and second opinion", page.locator('[data-fa="xbrl"]').count() == 1 and page.locator('[data-fa="second"]').count() == 1)
    page.click('[data-fa="xbrl"]')
    page.wait_for_selector(".verify .vmsg, .verify .vsum", timeout=20000)
    check("xbrl check reports (needs contact or runs)", page.locator(".verify .vmsg, .verify .vsum").count() >= 1)
    page.screenshot(path="logs/shots/verify.png")

    page.click('[data-page="pipeline"]')
    page.wait_for_selector("#v-pipeline *", timeout=8000)
    page.wait_for_timeout(600)
    check("pipeline page renders", page.locator("#v-pipeline").inner_text().strip() != "")
    page.screenshot(path="logs/shots/pipeline.png")
    page.click('[data-page="entities"]')
    page.wait_for_selector(".eitem", timeout=10000)
    check("entities page lists companies", page.locator(".eitem").count() >= 1)
    check("no JavaScript errors", not errs, "; ".join(errs[:3]))
    b.close()
print(f"\n{failed} failed" if failed else "\nall passed")
sys.exit(1 if failed else 0)
