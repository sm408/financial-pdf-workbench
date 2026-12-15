"""Browser test of in-place editing in the Finance view.  python tests/ui/ui_edit_test.py   (server must be running)"""
import sys

from playwright.sync_api import sync_playwright

failed = 0


def check(name, cond, extra=""):
    global failed
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
    failed += (not cond)


with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 1500, "height": 950})
    ctx.add_init_script("try{localStorage.setItem('ws','3');localStorage.setItem('page','\"library\"');localStorage.setItem('theme','\"dark\"')}catch(e){}")
    page = ctx.new_page()
    errs = []
    page.on("pageerror", lambda e: errs.append(str(e)))
    page.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
    page.goto("http://localhost:8765/")
    page.click('.folder[data-folder="filings"]')
    page.get_by_text("tesla-10k-excerpt.pdf").first.click()
    page.wait_for_selector('[data-v="finance"]')
    page.click('[data-v="finance"]')
    page.wait_for_selector(".fin-t", timeout=20000)
    page.click('.fitem:has-text("BS")')
    page.wait_for_selector(".fin-t tr.k-total")
    check("balance sheet is selected and shows 100% quality", "100%" in page.inner_text(".fitem.sel"))
    page.screenshot(path="logs/shots/fin_bs.png")
    page.click('[data-fa="edit"]')
    row = page.locator('tr[data-r^="cash-and-cash-equivalents"]').first
    cell = row.locator("td.num").first
    before = cell.inner_text()
    cell.dblclick()
    page.fill("input.cell-in", "17,139")
    page.keyboard.press("Enter")
    page.wait_for_selector("td.num.ed", timeout=10000)
    check("edited cell is marked", "17,139" in page.locator("td.num.ed").first.inner_text())
    check("the broken total is flagged", page.locator("td.num.bad").count() >= 1)
    page.screenshot(path="logs/shots/fin_bs_edited.png")
    page.click('[data-fm="checks"]')
    check("checks tab lists the failure", page.locator(".chk-row.fail").count() >= 1)
    page.click('[data-fm="table"]')
    page.click('[data-fa="undo"]')
    page.wait_for_function("document.querySelectorAll('td.num.ed').length === 0", timeout=10000)
    check("undo restores the original value", page.locator('tr[data-r^="cash-and-cash-equivalents"] td.num').first.inner_text() == before)
    check("no bad cells after undo", page.locator("td.num.bad").count() == 0)
    # row tool: indent
    page.locator('tr[data-r^="inventory"]').first.hover()
    page.locator('tr[data-r^="inventory"] [data-ra="in"]').first.click(force=True)
    page.wait_for_selector("tr.edr", timeout=10000)
    check("indent edit applied", page.locator("tr.edr").count() == 1)
    page.click('[data-fa="undo"]')
    page.wait_for_function("document.querySelectorAll('tr.edr').length === 0", timeout=10000)
    check("no JavaScript errors", not errs, "; ".join(errs[:3]))
    b.close()
print(f"\n{failed} failed" if failed else "\nall passed")
sys.exit(1 if failed else 0)
