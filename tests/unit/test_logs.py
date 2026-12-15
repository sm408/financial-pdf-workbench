"""Log filtering, statistics and clearing, against a throw-away in-memory database (never touches data/app.db).  python tests/unit/test_logs.py"""
import os, sqlite3, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from workbench.core import db
from workbench.server import activity
from workbench.parsing.pdf_parser import confidence

failed = 0
def check(name, cond, extra=""):
    global failed; print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else "")); failed += (not cond)

db._conn = sqlite3.connect(":memory:", check_same_thread=False); db._conn.row_factory = sqlite3.Row   # isolate from the real database
db.init()
now = time.time()
rows = [(now - 60 * 86400, "log", "info", "old a", "text", 1), (now - 60 * 86400, "log", "warn", "old b", "table", 2),
        (now - 3600, "log", "info", "recent 100% table", "table", 3), (now - 60, "log", "debug", "recent x" + "y" * 300, "processing", 4),
        (now - 60 * 86400, "event", "info", "history entry", None, None)]
db._conn.executemany("INSERT INTO logs(ts,kind,level,msg,stage,page) VALUES(?,?,?,?,?,?)", rows)

n = lambda **kw: len(activity.logs(**{"kind": "log", "ws": None, "after": 0, "limit": 100, "level": "", "stage": "", "doc": "", "q": "", "days": 0, "page": None, **kw}))
check("all log entries", n() == 4)
check("days filter", n(days=7) == 2)
check("stage filter", n(stage="table") == 2 and n(stage="table", days=7) == 1)
check("level filter", n(level="warn") == 1)
check("text search", n(q="recent") == 2)
check("search treats % literally", n(q="100%") == 1 and n(q="%") == 1)
check("page filter", n(page=3) == 1)
st = activity.log_stats(kind="log", ws=None, level="", stage="", doc="", q="", days=7)
check("stats count and size", st["n"] == 2 and st["bytes"] > 300 and st["all_count"] == 4, st)
check("stats by level", st["by_level"] == {"info": 1, "debug": 1}, st["by_level"])

try:
    activity.clear_logs(activity.ClearBody()); check("clear needs a criterion", False)
except Exception as e:
    check("clear needs a criterion", getattr(e, "status_code", 0) == 400)
r = activity.clear_logs(activity.ClearBody(older_than_days=30))
check("clear by age deletes old log entries only", r["deleted"] == 2 and r["remaining"] == 2, r)
check("history kept by default", db.q("SELECT COUNT(*) n FROM logs WHERE kind='event'")[0]["n"] == 1)
r = activity.clear_logs(activity.ClearBody(keep_mb=0.0004))    # ~420 bytes: only the newest (≈360 B) fits
check("clear by size keeps the newest entries within budget", r["deleted"] == 1 and r["remaining"] == 1 and db.q("SELECT msg FROM logs WHERE kind='log'")[0]["msg"].startswith("recent x"), r)
r = activity.clear_logs(activity.ClearBody(older_than_days=0, include_history=True))
check("older_than_days=0 with history clears everything", db.q("SELECT COUNT(*) n FROM logs")[0]["n"] == 0, r)

# --- confidence heuristics
tbl = lambda rows, det="lines": {"type": "table", "rows": rows, "header": rows[0], "detection": det, "id": 0}
good = tbl([["Item", "2025", "2024"], ["Revenue", "1,000", "900"], ["Cost", "(400)", "(350)"], ["Profit", "600", "550"]])
junk = tbl([["", "", ""], ["a#c", "x#y", ""], ["##", "", "@@"], ["¬¦", "~~", ""]], "text")
page = {"blocks": [good, junk, {"type": "text", "label": "text", "text": "Hello world", "id": 1}, {"type": "image", "id": 2}], "notes": []}
confidence.annotate_page(page)
check("clean table scores high", good["conf"] >= 0.9, good["conf"])
check("noisy table scores low with reasons", junk["conf"] < 0.6 and junk["conf_why"], (junk["conf"], junk["conf_why"]))
check("native text 0.99, image unscored", page["blocks"][2]["conf"] == 0.99 and page["blocks"][3]["conf"] is None)
ocr = {"blocks": [{"type": "text", "label": "text", "text": "|| ~~ ## @@ ^^ ¬¬ ¦¦", "id": 0}], "notes": ["scanned page: OCR applied (eng)"]}
confidence.annotate_page(ocr)
check("garbled OCR text scores low", ocr["conf"] < 0.6, ocr["conf"])
check("scanned page with nothing found is suspicious", confidence.annotate_page({"blocks": [], "notes": ["scanned page: OCR applied (eng)"]})["conf"] == 0.3)
check("document confidence + low pages", confidence.document_confidence([{"page": 1, "conf": 0.9}, {"page": 2, "conf": 0.3}]) == (0.6, [2]))
print(f"\n{failed} failed" if failed else "\nall passed"); sys.exit(1 if failed else 0)
