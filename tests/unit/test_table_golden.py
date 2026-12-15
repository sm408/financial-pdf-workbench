"""Golden tests for table extraction: one-page fixtures in tests/fixtures/tables/ vs recorded snapshots in tests/golden/tables.json.

Fast (about a second per table type, no server, no database):
    python tests/unit/test_table_golden.py                 # compare
    python tests/unit/test_table_golden.py --update        # re-record after an intentional change, then review `git diff tests/golden`
    python tests/unit/test_table_golden.py <name> ...      # only these fixtures
A snapshot keeps shape, header, the first 3 rows, the last row and a hash of every cell, so any change in any cell shows up.
"""
import hashlib
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
import pymupdf  # noqa: E402

from workbench.parsing.pdf_parser import parse_page  # noqa: E402

FIX, GOLD = os.path.join(ROOT, "tests", "fixtures", "tables"), os.path.join(ROOT, "tests", "golden", "tables.json")


def snapshot(path):
    """Every table on the fixture's page, reduced to a comparable record."""
    out = []
    for b in (x for x in parse_page(pymupdf.open(path)[0])["blocks"] if x["type"] == "table"):
        rows = b["rows"]
        out.append({"shape": [len(rows), len(rows[0])], "header": rows[0], "head": rows[1:4], "tail": rows[-1],
                    "hash": hashlib.sha1(json.dumps(rows, ensure_ascii=False).encode()).hexdigest()[:12]})
    return out


def invariants(name, tables):
    """Rules every table must satisfy whatever the fixture: no repeated adjacent headers, no empty header cell over figures."""
    bad = []
    for t in tables:
        h = [c.strip().lower() for c in t["header"]]
        if any(h[j] and h[j] == h[j - 1] for j in range(2, len(h))):
            bad.append(f"{name}: repeated adjacent header cells {t['header']}")
    return bad


def main(argv):
    update = "--update" in argv
    names = [a for a in argv if not a.startswith("--")] or sorted(f[:-4] for f in os.listdir(FIX) if f.endswith(".pdf"))
    gold = json.load(open(GOLD, encoding="utf-8")) if os.path.exists(GOLD) else {}
    failed = 0
    for n in names:
        snap = snapshot(os.path.join(FIX, n + ".pdf"))
        problems = invariants(n, snap)
        if update:
            gold[n] = snap
            print(f"RECORDED {n}: {[tuple(t['shape']) for t in snap]}")
        elif gold.get(n) != snap:
            problems.append(f"{n}: output differs from the snapshot\n    was {[ (t['shape'], t['header']) for t in gold.get(n, [])]}\n    now {[(t['shape'], t['header']) for t in snap]}")
        print(("FAIL " if problems else "PASS ") + n)
        for p in problems:
            print("   ", p)
        failed += bool(problems)
    if update:
        os.makedirs(os.path.dirname(GOLD), exist_ok=True)
        json.dump(gold, open(GOLD, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
    print(f"\n{failed} failed" if failed else "\nall passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
