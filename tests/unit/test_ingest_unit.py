"""SEC discovery logic with a mocked SEC response (no network, no contact needed).  python tests/unit/test_ingest_unit.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from workbench import ingest
failed = 0
def check(name, cond, extra=""):
    global failed; print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else "")); failed += (not cond)
SUB = {"filings": {"recent": {
    "form": ["8-K", "10-Q", "8-K", "10-K", "DEF 14A", "4", "10-K", "10-K/A"], "filingDate": ["2026-07-22", "2026-04-23", "2026-01-28", "2026-01-29", "2025-09-17", "2025-05-01", "2025-01-30", "2025-03-01"],
    "reportDate": ["2026-07-22", "2026-03-31", "2026-01-28", "2025-12-31", "2025-11-06", "", "2024-12-31", "2024-12-31"],
    "primaryDocument": ["a.htm", "q1.htm", "b.htm", "tsla-20251231.htm", "def.htm", "x.xml", "tsla-20241231.htm", "k-a.htm"],
    "accessionNumber": ["0001-26-000001", "0001-26-000002", "0001-26-000003", "0001-26-000004", "0001-25-000005", "0001-25-000006", "0001-25-000007", "0001-25-000008"],
    "items": ["2.02,9.01", "", "5.02", "", "", "", "", ""]}, }, "files": []}
from workbench.ingest import sec as _sec  # noqa: E402  (the function lives in this submodule now)
_sec.sec_get = lambda url, as_json=True, timeout=60: SUB
items = ingest.edgar_catalog("TSLA", "0001318605", years=5)
kinds = [(i["kind"], i["fiscal_year"]) for i in items]
check("annual reports found", ("annual", 2025) in kinds and ("annual", 2024) in kinds, kinds)
check("quarterly report found", ("interim", 2026) in kinds)
check("only earnings 8-Ks (item 2.02) kept", sum(k == "earnings-release" for k, _ in kinds) == 1, kinds)
check("proxy statement found", any(k == "proxy" for k, _ in kinds))
check("insider forms ignored", len(items) == 6 and not any(i["form"] == "4" for i in items), [i["form"] for i in items])
check("filing URLs point at EDGAR archives", items[3]["url"] == "https://www.sec.gov/Archives/edgar/data/1318605/000126000004/tsla-20251231.htm" or "Archives/edgar/data/1318605/" in items[3]["url"], items[3]["url"])
only = ingest.edgar_catalog("TSLA", "0001318605", years=5, kinds=["annual"]); check("kind filter", all(i["kind"] == "annual" for i in only) and len(only) == 3, [i["form"] for i in only])
check("classifier", ingest.classify("Annual Report 2024") == "annual" and ingest.classify("Q2 results presentation") == "presentation" and ingest.classify("Notice of AGM") == "proxy" and ingest.classify("Sustainability report 2023") == "sustainability")
os.environ.pop("SEC_USER_AGENT", None); 
check("SEC needs a contact before any call", ingest.sec_ua() is None or "@" in ingest.sec_ua())
print(f"\n{failed} failed" if failed else "\nall passed"); sys.exit(1 if failed else 0)
