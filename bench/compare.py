"""Score the engine outputs in logs/bench/*.json and write a markdown report.

usage: python bench/compare.py <pdf> [outdir]

Ground truth, so engines are not graded against each other:
  * numbers  - every numeric word the PDF itself places inside the reference table region
  * headers  - column headers read off the printed pages (Tesla FY2024 10-K excerpt, pages 3-7)
  * labels   - row labels taken from the PDF text of the reference region
"""
import json
import os
import re
import sys
from collections import Counter

import pymupdf

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import norm_cell, words_of  # noqa: E402

pdf = sys.argv[1]
out = sys.argv[2] if len(sys.argv) > 2 else "logs/bench"
ENGINES = ["rules", "docling-fast", "docling", "tatr-fin", "tatr-all"]
LABEL = {"rules": "Rule-based (this app)", "docling-fast": "Docling (TableFormer fast)", "docling": "Docling (TableFormer accurate)",
         "tatr-fin": "Table Transformer v1.1-fin", "tatr-all": "Table Transformer v1.1-all"}
YE = "Year Ended December 31, "
EXPECTED = {  # value-column headers, as printed
    3: ["December 31, 2024", "December 31, 2023"],
    4: [YE + "2024", YE + "2023", YE + "2022"], 5: [YE + "2024", YE + "2023", YE + "2022"], 7: [YE + "2024", YE + "2023", YE + "2022"],
    6: ["Redeemable Noncontrolling Interests", "Common Stock Shares", "Common Stock Amount", "Additional Paid-In Capital",
        "Accumulated Other Comprehensive Income (Loss)", "Retained Earnings", "Total Stockholders’ Equity",
        "Noncontrolling Interests in Subsidiaries", "Total Equity"],
}
PAGES = [3, 4, 5, 6, 7, 10, 11]
NUM = re.compile(r"^\(?-?[\d.,]*\d[\d.,]*\)?%?$|^-$")


def num_tokens(cells):
    toks = []
    for c in cells:
        for t in norm_cell(c).split():
            t = t.lstrip("$€£")
            if NUM.match(t):
                toks.append(t)
    return toks


def f1(a, b):
    a, b = Counter(a), Counter(b)
    hit = sum((a & b).values())
    if not hit:
        return 0.0
    p, r = hit / sum(b.values()), hit / sum(a.values())
    return 2 * p * r / (p + r)


data = {e: json.load(open(f"{out}/{e}.json", encoding="utf-8")) for e in ENGINES if os.path.exists(f"{out}/{e}.json")}
ref = {t["page"]: t for t in data["rules"]["tables"]}          # region + label reference
doc = pymupdf.open(pdf)
ref_tokens, ref_labels = {}, {}
for pg in PAGES:
    if pg not in ref:
        continue
    x0, y0, x1, y1 = ref[pg]["bbox"]
    words = [w[4] for w in doc[pg - 1].get_text("words", clip=pymupdf.Rect(x0 - 2, y0 - 2, x1 + 2, y1 + 2))]
    ref_tokens[pg] = num_tokens(words)
    ref_labels[pg] = {" ".join(words_of(r[0])) for r in ref[pg]["rows"][1:] if r[0]}

results = {}
for e, d in data.items():
    per = {}
    for pg in PAGES:
        cands = [t for t in d["tables"] if t["page"] == pg]
        if not cands:
            per[pg] = None
            continue
        best = max(cands, key=lambda t: f1(ref_tokens.get(pg, []), num_tokens(c for r in t["rows"] for c in r)))
        eng = num_tokens(c for r in best["rows"] for c in r)
        rt = Counter(ref_tokens.get(pg, []))
        hit = sum((rt & Counter(eng)).values())
        rec = hit / max(1, sum(rt.values()))
        prec = hit / max(1, len(eng))
        labels = {" ".join(words_of(r[0])) for r in best["rows"] if r and r[0]}
        lab = len(labels & ref_labels.get(pg, set())) / max(1, len(ref_labels.get(pg, set())))
        hdr_f1 = hdr_exact = ncol_ok = None
        if pg in EXPECTED:
            exp = EXPECTED[pg]
            first = best["rows"][0][1:] if best["rows"] else []
            # a header row has an empty label cell; otherwise row 0 is already data and the engine found no header
            header = [h for h in first if h] if best["rows"] and not best["rows"][0][0] else []
            used, scores, exact = set(), [], 0
            for i, ex in enumerate(exp):
                opts = [(f1(words_of(ex), words_of(h)), j) for j, h in enumerate(header) if j not in used]
                s, j = max(opts, default=(0, None))
                if j is not None:
                    used.add(j)
                scores.append(s)
                if i < len(header) and words_of(header[i]) == words_of(ex) and len(header) == len(exp):
                    exact += 1
            hdr_f1, hdr_exact = sum(scores) / len(exp), exact / len(exp)
            ncol_ok = (len(best["rows"][0]) - 1) == len(exp)
        per[pg] = {"recall": rec, "precision": prec, "labels": lab, "hdr_f1": hdr_f1, "hdr_exact": hdr_exact, "ncol_ok": ncol_ok,
                   "rows": len(best["rows"]), "cols": len(best["rows"][0])}
    extra = sum(1 for t in d["tables"] if t["page"] not in PAGES)
    found = [p for p in per.values() if p]
    avg = lambda k, rows=found: sum(r[k] for r in rows if r[k] is not None) / max(1, sum(1 for r in rows if r[k] is not None))
    hdr_rows = [per[p] for p in EXPECTED if per.get(p)]
    results[e] = {"found": len(found), "extra": extra, "recall": avg("recall"), "precision": avg("precision"), "labels": avg("labels"),
                  "hdr_f1": sum((r["hdr_f1"] or 0) for r in hdr_rows) / len(EXPECTED), "hdr_exact": sum((r["hdr_exact"] or 0) for r in hdr_rows) / len(EXPECTED),
                  "ncol": sum(bool(r["ncol_ok"]) for r in hdr_rows), "per": per, "m": d["metrics"]}

pct = lambda x: f"{x * 100:.0f}%"
L = ["# Engine benchmark", "", f"PDF: `{os.path.basename(pdf)}` — {len(doc)} pages, {len(PAGES)} reference tables (pages {', '.join(map(str, PAGES))}). "
     f"CPU-only, {data['rules']['metrics']['cores']} logical cores, no GPU. One fresh process per engine.", "",
     "## Time and resources", "", "| Engine | Wall | Model load | Processing | s / page | CPU time | CPU util | Peak RAM |", "|---|---|---|---|---|---|---|---|"]
for e, r in results.items():
    m = r["m"]
    L.append(f"| {LABEL[e]} | **{m['wall_s']} s** | {m.get('load_s', 0)} s | {m.get('run_s', 0)} s | {m.get('run_s', 0) / len(doc):.1f} | {m['cpu_s']} s | "
             f"{m['cpu_util']:.1f}× | **{m['peak_rss_mb']} MB** |")
base = results["rules"]["m"]
L += ["", "Relative to the rule-based parser: " + ", ".join(f"{LABEL[e]} {r['m']['wall_s'] / base['wall_s']:.1f}× time / {r['m']['peak_rss_mb'] / base['peak_rss_mb']:.1f}× RAM"
                                                               for e, r in results.items() if e != "rules") + ".", "",
      "## Accuracy against the PDF's own text", "", "| Engine | Tables found | Extra | Number recall | Number precision | Row-label recall | Header match (F1) | Header exact | Column count right |",
      "|---|---|---|---|---|---|---|---|---|"]
for e, r in results.items():
    L.append(f"| {LABEL[e]} | {r['found']}/{len(PAGES)} | {r['extra']} | {pct(r['recall'])} | {pct(r['precision'])} | {pct(r['labels'])} | {pct(r['hdr_f1'])} | "
             f"{pct(r['hdr_exact'])} | {r['ncol']}/{len(EXPECTED)} |")
L += ["", "Header scores average over the 5 statements with known printed headers (pages 3-7); a missing table or missing header counts as 0.", "",
      "## Per page", "", "| Page | " + " | ".join(LABEL[e] for e in results) + " |", "|---|" + "---|" * len(results)]
for pg in PAGES:
    cells = []
    for e, r in results.items():
        x = r["per"].get(pg)
        cells.append("—" if not x else f"rec {pct(x['recall'])} · lbl {pct(x['labels'])}" + (f" · hdr {pct(x['hdr_f1'])}" if x["hdr_f1"] is not None else "") + f" · {x['rows']}×{x['cols']}")
    L.append(f"| {pg} | " + " | ".join(cells) + " |")
L += ["", "## Sample headers (page 4 — shared “Year Ended December 31,” over three years; page 6 — equity statement)", ""]
for e in results:
    for pg in (4, 6):
        t = next((t for t in data[e]["tables"] if t["page"] == pg), None)
        L.append(f"- **{LABEL[e]}** p{pg}: " + (" | ".join(h or "∅" for h in t["rows"][0]) if t else "*(no table)*"))
open(f"{out}/report.md", "w", encoding="utf-8").write("\n".join(L))
print("\n".join(L))
