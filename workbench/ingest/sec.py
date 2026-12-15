"""SEC EDGAR access: throttled requests, ticker resolution and filing catalogs."""

import json
import os
import time
import urllib.parse
import urllib.request
from workbench.core import db

from .settings import FORM_KIND, NeedContact, _last, _lock, sec_ua


def _throttle(gap=0.22):
    with _lock:
        wait = _last[0] + gap - time.time()
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()


def sec_get(url, as_json=True, timeout=60):
    """Rate-limited GET to SEC EDGAR with the configured contact User-Agent."""
    ua = sec_ua()
    if not ua:
        raise NeedContact("SEC requires you to identify yourself. Enter your name and e-mail under Pipeline → Settings (e.g. 'Jane Doe jane@example.com').")
    _throttle()
    data = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": ua, "Accept-Encoding": "identity"}), timeout=timeout).read()
    return json.loads(data) if as_json else data


# ----------------------------------------------------------------------------------------------- resolve
def _tickers():
    path = os.path.join(db.CACHE, "sec_tickers.json")
    if not os.path.exists(path) or time.time() - os.path.getmtime(path) > 7 * 86400:
        data = sec_get("https://www.sec.gov/files/company_tickers.json")
        json.dump(data, open(path, "w", encoding="utf-8"))
    return list(json.load(open(path, encoding="utf-8")).values())


def resolve(query):
    """'TSLA' or 'tesla' -> {ticker, cik, name} from SEC's company list; None if unknown."""
    import difflib
    q = (query or "").strip()
    rows = _tickers()
    for r in rows:
        if r["ticker"].upper() == q.upper():
            return {"ticker": r["ticker"].upper(), "cik": str(r["cik_str"]).zfill(10), "name": r["title"]}
    names = {r["title"].lower(): r for r in rows}
    hit = [n for n in names if q.lower() in n] or difflib.get_close_matches(q.lower(), list(names), n=1, cutoff=0.75)
    if hit:
        r = names[sorted(hit, key=len)[0]]
        return {"ticker": r["ticker"].upper(), "cik": str(r["cik_str"]).zfill(10), "name": r["title"]}
    return None


# ----------------------------------------------------------------------------------------------- discovery
def edgar_catalog(ticker, cik, years=5, kinds=None):
    """Filings of the last `years` years as catalog items (no downloading yet)."""
    sub = sec_get(f"https://data.sec.gov/submissions/CIK{cik}.json")
    cutoff = f"{time.gmtime().tm_year - years}-01-01"
    blocks = [sub["filings"]["recent"]]
    for f in sub["filings"].get("files", []):
        if f.get("filingTo", "9") >= cutoff:
            blocks.append(sec_get(f"https://data.sec.gov/submissions/{f['name']}"))
    items = []
    for b in blocks:
        for i in range(len(b["form"])):
            form, filed = b["form"][i], b["filingDate"][i]
            if filed < cutoff:
                continue
            kind = FORM_KIND.get(form) or ("earnings-release" if form == "8-K" and "2.02" in (b.get("items") or [""] * (i + 1))[i] else None)
            if not kind or (kinds and kind not in kinds):
                continue
            acc, doc = b["accessionNumber"][i], b["primaryDocument"][i]
            rep = b["reportDate"][i] or filed
            base = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}"
            items.append({"entity": ticker, "kind": kind, "fiscal_year": int(rep[:4]) if kind != "proxy" else int(filed[:4]), "period_end": rep if kind in ("annual", "interim") else None,
                          "filed": filed, "title": f"{form} filed {filed}" + (f" for period {rep}" if b["reportDate"][i] else ""), "url": f"{base}/{doc}", "source": "sec", "form": form,
                          "acc": acc})
    return items
