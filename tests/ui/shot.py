"""Headless-browser screenshot helper:  python tests/ui/shot.py <out.png> <path> [step ...]
steps:  ws=<id> (select workspace)  click=<css>  text=<visible text to click>  wait=<ms>  scroll=<css>  type=<css>::<text>  w=<px> h=<px>
Reports console errors so UI bugs show up without a human looking."""
import sys

from playwright.sync_api import sync_playwright

out, path, steps = sys.argv[1], sys.argv[2], sys.argv[3:]
W, H, ws = 1440, 900, None
for s in steps:
    if s.startswith("w="):
        W = int(s[2:])
    if s.startswith("h="):
        H = int(s[2:])
    if s.startswith("ws="):
        ws = s[3:]
with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": W, "height": H})
    page = ctx.new_page()
    errs = []
    page.on("console", lambda m: errs.append(f"console.{m.type}: {m.text}") if m.type in ("error", "warning") else None)
    page.on("pageerror", lambda e: errs.append(f"pageerror: {e}"))
    if ws:
        ctx.add_init_script(f"try{{localStorage.setItem('ws','{ws}');localStorage.setItem('theme','\"dark\"')}}catch(e){{}}")
    page.goto("http://localhost:8765" + path)
    page.wait_for_timeout(1200)
    for s in steps:
        k, _, v = s.partition("=")
        try:
            if k == "click":
                page.click(v, timeout=8000)
            elif k == "text":
                page.get_by_text(v, exact=False).first.click(timeout=8000)
            elif k == "wait":
                page.wait_for_timeout(int(v))
            elif k == "scroll":
                page.locator(v).first.scroll_into_view_if_needed()
            elif k == "type":
                sel, _, txt = v.partition("::")
                page.fill(sel, txt)
        except Exception as e:
            errs.append(f"step {s}: {str(e).splitlines()[0]}")
        page.wait_for_timeout(500)
    page.screenshot(path=out)
    b.close()
print("saved", out, "| issues:", errs or "none")
