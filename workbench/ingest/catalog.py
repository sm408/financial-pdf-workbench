"""Classify filings and build report catalogs from company IR pages."""

import os
import re
import time
import urllib.parse
import urllib.request

from .settings import sec_ua


def classify(text, url=""):
    """Classify a report by its title/URL: annual, interim, proxy, presentation, sustainability, other."""
    t = (text + " " + url).lower()
    for kind, rx in (("sustainability", r"sustainab|esg|csr|climate|impact report"), ("proxy", r"proxy|agm|annual general meeting|notice of (annual )?meeting|shareholder meeting|general meeting|def ?14a"),
                     ("presentation", r"presentation|investor day|slides|deck|webcast"), ("earnings-release", r"press release|earnings release|results release|shareholder letter|update letter"),
                     ("interim", r"quarter|q[1-4]\b|interim|half[- ]year|six months|9m|nine months|10-q|h[12]\b"), ("annual", r"annual report|10-k|20-f|integrated report|annual and sustainability|form 10-k|financial report|audited")):
        if re.search(rx, t):
            return kind
    return "other"


def ir_catalog(ticker, site, years=5, kinds=None, max_pages=14):
    """Crawl an investor-relations site with headless Chromium for PDF links (best effort; many sites block bots)."""
    from playwright.sync_api import sync_playwright
    host = urllib.parse.urlparse(site if "//" in site else "https://" + site).netloc
    start = site if "//" in site else "https://" + site
    seen, queue, found = set(), [start], {}
    good = re.compile(r"invest|financ|report|result|annual|quarter|sec-?filing|archive|document|presentation|governance|shareholder|earnings|download|publication", re.I)
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_context(user_agent=sec_ua() or None).new_page()
        while queue and len(seen) < max_pages:
            url = queue.pop(0)
            if url in seen:
                continue
            seen.add(url)
            try:
                resp = page.goto(url, wait_until="domcontentloaded", timeout=30000)
                if not resp or resp.status >= 400:
                    continue
                page.wait_for_timeout(1500)
                links = page.eval_on_selector_all("a[href]", "els => els.map(e => [(e.innerText || e.title || '').trim().slice(0,140), e.href])")
            except Exception:
                continue
            for text, href in links:
                clean = href.split("#")[0]
                if re.search(r"\.pdf($|\?)", clean, re.I):
                    kind = classify(text, clean)
                    if kinds and kind not in kinds:
                        continue
                    m = re.search(r"(20\d{2}|19\d{2})", text + " " + clean)
                    fy = int(m.group(1)) if m else None
                    if fy and fy < time.gmtime().tm_year - years:
                        continue
                    found.setdefault(clean, {"entity": ticker, "kind": kind, "fiscal_year": fy, "period_end": None, "filed": None, "title": text or os.path.basename(clean),
                                             "url": clean, "source": "ir", "form": None})
                elif urllib.parse.urlparse(clean).netloc == host and good.search(clean + " " + text) and clean not in seen and len(queue) < 40:
                    queue.append(clean)
        b.close()
    return list(found.values())


# ----------------------------------------------------------------------------------------------- download
def _printed_ok(data):
    return data[:4] == b"%PDF" and len(data) > 20000
