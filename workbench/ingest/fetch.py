"""Download reports: HTML-to-PDF conversion, earnings exhibits, direct PDF fetch."""

import re
import urllib.parse
import urllib.request

from .settings import NeedContact, sec_ua
from .sec import sec_get
from .catalog import _printed_ok


def html_to_pdf(url, ua):
    """Render an HTML filing to PDF with headless Chromium (Playwright)."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_context(user_agent=ua).new_page()
        page.goto(url, wait_until="load", timeout=240000)
        if "Undeclared Automated Tool" in page.content()[:4000]:
            b.close()
            raise NeedContact("SEC rejected the request: use a real name and e-mail in Settings.")
        data = page.pdf(format="Letter", print_background=True, margin={"top": "0.5in", "bottom": "0.5in", "left": "0.5in", "right": "0.5in"})
        b.close()
    return data


def earnings_exhibit(item):
    """8-K cover page -> the EX-99.1 press release in the same filing."""
    base = item["url"].rsplit("/", 1)[0]
    idx = sec_get(base + "/index.json")
    names = [f["name"] for f in idx["directory"]["item"]]
    pick = next((n for n in names if re.search(r"ex-?99[-_.]?1?.*\.(htm|html|pdf)$", n, re.I)), None) or next((n for n in names if re.search(r"ex-?99", n, re.I)), None)
    return f"{base}/{pick}" if pick else item["url"]


def fetch_pdf(item):
    """Download a catalog item and return its PDF bytes."""
    url = item["url"]
    if item["source"] == "sec":
        if item["kind"] == "earnings-release":
            url = earnings_exhibit(item)
        if re.search(r"\.pdf($|\?)", url, re.I):
            data = sec_get(url, as_json=False, timeout=180)
        else:
            data = html_to_pdf(url, sec_ua() or "")
    else:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (PDF Workbench)", "Accept": "application/pdf,*/*"})
        data = urllib.request.urlopen(req, timeout=180).read()
    if not _printed_ok(data):
        raise RuntimeError("download did not produce a PDF")
    return data
