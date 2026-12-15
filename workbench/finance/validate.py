"""Validation of structured finance tables with facts the document must satisfy.

validate(doc) adds `checks` to every table and a `quality` block; returns a summary. A check is
  {rule, status: pass|fail, severity: error|warn|info, table_id, row_id?, period?, label, expected, actual, diff, detail}
Rules (within a table): components_sum_to_total, balance_sheet_balances, gross_profit, operating_income, change_abs, change_pct
Rules (across tables):  net_income_matches_cash_flow, cash_end_covers_balance_sheet_cash
"""
import re
from collections import defaultdict

from workbench.finance import i18n


def _close(a, b, rel=0.005, ab=1.0):
    return abs(a - b) <= max(ab, rel * max(abs(a), abs(b)))


def _chk(rule, ok, t, severity="error", row=None, period=None, expected=None, actual=None, detail=""):
    d = None if expected is None or actual is None else round(actual - expected, 4)
    return {"rule": rule, "status": "pass" if ok else "fail", "severity": severity if not ok else "info", "table_id": t["table_id"],
            "row_id": row["row_id"] if row else None, "label": row["label"] if row else None, "period": period,
            "expected": expected, "actual": actual, "diff": d, "detail": detail}


def _by_concept(t):
    out = defaultdict(list)
    for r in t["rows"]:
        if r["concept"] and r["kind"] != "section":
            out[r["concept"]].append(r)
    return out


def _sum_checks(t):
    """A 'total' row equals the sum of the lines (or lines + sub-totals) that share its parent in the hierarchy."""
    out, rows = [], t["rows"]
    for i, r in enumerate(rows):
        if r["kind"] != "total" or not r["values"]:
            continue
        parent = r["path"][:-1]
        if not parent:
            continue
        if i and rows[i - 1]["kind"] in ("total", "section") and rows[i - 1]["path"][:-1] == parent:
            continue                          # a total straight after another total / its section has no components of its own
        block = []
        for j in range(i - 1, -1, -1):
            q = rows[j]
            if q["path"][:-1] != parent or q["kind"] == "section":
                if q["kind"] == "section" or q["level"] <= r["level"] - 1 and q["path"][:-1] != parent:
                    break
                continue
            block.append(q)
        block.reverse()
        lines = [q for q in block if q["kind"] == "line" and q["values"]]
        if len(lines) < 2:
            continue
        for k, v in r["values"].items():
            if k.endswith(":pct"):
                continue                                  # percentages of a total are not additive
            col = lambda q: q["values"].get(k)
            if any(col(q) is None for q in lines):
                continue
            a = sum(col(q) for q in lines)
            run, pend = 0.0, 0.0                      # alternative: sub-totals replace the lines above them
            for q in block:
                if q["kind"] == "total" and col(q) is not None:
                    run, pend = run + col(q), 0.0
                elif q["kind"] == "line" and col(q) is not None:
                    pend += col(q)
            direct = [q for q in rows[:i] if q["path"][:len(parent)] == parent and q["kind"] == "line" and len(q["path"]) == len(parent) + 1 and k in q["values"]]
            subs = [q for q in rows[:i] if q["path"][:len(parent)] == parent and q["kind"] == "total" and len(q["path"]) == len(parent) + 2 and k in q["values"]]
            nested = sum(q["values"][k] for q in direct) + sum(q["values"][k] for q in subs)   # lines + totals of child sections
            under = [q for q in rows[:i] if q["path"][:len(parent)] == parent and q["kind"] == "line" and k in q["values"]]   # every line below, any depth
            everything = sum(q["values"][k] for q in under)
            ok = _close(v, a) or _close(v, run + pend) or (bool(subs) and _close(v, nested)) or (len(under) >= 2 and _close(v, everything))
            top = min(q["level"] for q in lines)
            outer = [q for q in lines if q["level"] == top]      # without "of which" lines: indented under a line that already includes them
            ok = ok or (2 <= len(outer) < len(lines) and _close(v, sum(col(q) for q in outer)))
            if not ok and run and re.search(r"(?:合計|合计|합계|총계)\s*$", r["label"] or ""):
                ok = _close(v, pend)                             # その他の包括利益累計額合計: a second total covers only the lines since the previous one
            out.append(_chk("components_sum_to_total", ok, t, "error", r, k, expected=round(a, 4), actual=v,
                            detail=f"{len(lines)} lines under {' > '.join(parent) or 'the table'}"))
    return out


def _identity(t, rule, target, plus, minus=(), severity="error", rel=0.005):
    """target = sum(plus) - sum(minus), per period."""
    c = _by_concept(t)
    if not all(c.get(x) for x in (target, *plus)):
        return []
    out = []
    tr = c[target][-1] if target != "TotalLiabilitiesAndEquity" else c[target][-1]
    for k, v in tr["values"].items():
        try:
            exp = sum(c[x][-1]["values"][k] for x in plus) - sum(c[x][-1]["values"][k] for x in minus if c.get(x))
        except KeyError:
            continue
        out.append(_chk(rule, _close(v, exp, rel), t, severity, tr, k, expected=exp, actual=v))
    return out


def _change_checks(t):
    out, cols = [], {c["key"]: c for c in t["columns"]}
    for k, c in cols.items():
        m = re.match(r"(\d{4})-vs-(\d{4}):(abs|pct)", k)
        if not m:
            continue
        ka = next((x["key"] for x in t["columns"] if x["measure"] == "value" and x["key"].endswith(m[1])), None)
        kb = next((x["key"] for x in t["columns"] if x["measure"] == "value" and x["key"].endswith(m[2])), None)
        if not ka or not kb:
            continue
        for r in t["rows"]:
            a, b, ch = r["values"].get(ka), r["values"].get(kb), r["values"].get(k)
            if a is None or b is None or ch is None:
                continue
            if m[3] == "abs":
                out.append(_chk("change_abs", _close(a - b, ch, 0.01, 1.5), t, "warn", r, k, expected=round(a - b, 4), actual=ch))
            elif b:
                exp = (a - b) / abs(b) * 100
                out.append(_chk("change_pct", abs(exp - ch) <= max(1.5, abs(exp) * 0.03), t, "warn", r, k, expected=round(exp, 2), actual=ch,
                                detail="percentage change vs prior year"))
    return out


BAL_RX = re.compile(r"^\s*(balance|saldo|bilanz|solde)\b", re.I)
TOTAL_COL_RX = re.compile(r"jumlah ekuitas|total (stockholders|shareholders)?.? ?equity|gesamt", re.I)
NCI_RX = re.compile(r"non.?controlling|nonpengendali|non.?pengendali|kepentingan non", re.I)


def _equity_checks(t):
    """Opening balance + movements = closing balance for every component; owners' equity + non-controlling interests = total equity on every row."""
    out, comps, rows = [], [c for c in t["columns"] if c["measure"] == "component"], t["rows"]
    if len(comps) < 3:
        return out
    tot, nci, own = comps[-1], comps[-2], comps[-3]
    if TOTAL_COL_RX.search(tot["label"] or "") and NCI_RX.search(nci["label"] or ""):
        for r in rows:
            v = r["values"]
            if all(c["key"] in v for c in (tot, nci, own)):
                out.append(_chk("equity_row_adds_up", _close(v[own["key"]] + v[nci["key"]], v[tot["key"]]), t, "error", r, tot["key"],
                                expected=round(v[own["key"]] + v[nci["key"]], 4), actual=v[tot["key"]], detail="owners' equity + non-controlling interests = total equity"))
    anchors = [i for i, r in enumerate(rows) if BAL_RX.match(r["label"] or "") and r["values"]]
    for a, b in zip(anchors, anchors[1:]):
        moves = [r for r in rows[a + 1:b] if r["values"] and r["kind"] != "section"]
        if not moves:
            continue
        for c in comps:
            k = c["key"]
            if k in rows[a]["values"] and k in rows[b]["values"]:
                exp = rows[a]["values"][k] + sum(m["values"].get(k, 0.0) for m in moves)
                out.append(_chk("equity_roll_forward", _close(exp, rows[b]["values"][k]), t, "error", rows[b], k, expected=round(exp, 4), actual=rows[b]["values"][k],
                                detail=f"{rows[a]['label']} + {len(moves)} movements"))
    return out


def _cash_flow_checks(t):
    if t["statement"] != "cash_flow" and len(t["rows"]) < 10:
        return []          # a short note/analysis table of cash-flow lines has no FX or other rows: its three flows cannot be expected to sum to the net change
    out, c = [], _by_concept(t)
    last = lambda name: c[name][-1] if c.get(name) else None
    nets = [last("NetCashOperating"), last("NetCashInvesting"), last("NetCashFinancing")]
    chg = last("NetChangeInCash")
    if all(nets) and chg:
        for k, v in chg["values"].items():
            if all(k in n["values"] for n in nets):
                exp = sum(n["values"][k] for n in nets)
                fxr = next((r for r in t["rows"] if r is not chg and k in r["values"] and re.search(i18n.FX_LABEL, r["label"], re.I)), None)
                ok = _close(v, exp) or (fxr is not None and _close(v, exp + fxr["values"][k]))     # many GAAPs count the exchange effect in the net change
                out.append(_chk("cash_flow_net_change", ok, t, "error", chg, k, expected=round(exp, 4), actual=v, detail="operating + investing + financing (+ exchange-rate effect) = net change in cash"))
    beg, end = last("CashBeginning"), last("CashEnding")
    if chg and beg and end:
        ids = {chg["row_id"], beg["row_id"], end["row_id"]}
        fx = next((r for r in t["rows"] if r["kind"] != "section" and r["row_id"] not in ids and r["values"] and not r["concept"]
                   and re.search(i18n.FX_LABEL, r["label"] + " " + (r.get("label_alt") or ""), re.I)), None)
        for k, v in end["values"].items():
            if k in beg["values"] and k in chg["values"]:
                base = beg["values"][k] + chg["values"][k]
                ok = _close(v, base) or (fx is not None and k in fx["values"] and _close(v, base + fx["values"][k]))
                out.append(_chk("cash_flow_roll", ok, t, "error", end, k, expected=round(base + (fx["values"].get(k, 0) if fx else 0), 4), actual=v,
                                detail="beginning cash + net change (+ exchange-rate effect) = ending cash"))
    return out


def _income_checks(t):
    out, c = [], _by_concept(t)
    pbt, tax, ni = (c.get(x) for x in ("IncomeBeforeTax", "IncomeTaxExpense", "NetIncome"))
    if pbt and tax and ni:
        for k, v in ni[0]["values"].items():
            if k in pbt[0]["values"] and k in tax[0]["values"]:
                a, b = pbt[0]["values"][k], tax[0]["values"][k]
                out.append(_chk("net_income_after_tax", _close(v, a - abs(b)) or _close(v, a + abs(b)), t, "error", ni[0], k, expected=round(a - abs(b), 4), actual=v,
                                detail="profit before tax − income tax = net income"))
    return out


def validate(doc):
    """Run all validation rules on a finance document and attach the results."""
    tables = doc["tables"]
    for t in tables:
        hint = t.get("statement_hint", t["statement"])
        t["checks"] = _sum_checks(t) + _change_checks(t)
        if hint == "equity_statement":
            t["checks"] += _equity_checks(t)
        if hint == "cash_flow":
            t["checks"] += _cash_flow_checks(t)
        if hint in ("income_statement", "comprehensive_income"):
            t["checks"] += _income_checks(t)
        if t.get("statement_hint", t["statement"]) == "balance_sheet":
            t["checks"] += _identity(t, "balance_sheet_balances", "TotalAssets", ["TotalLiabilitiesAndEquity"], rel=0.0005)
        if hint in ("income_statement", "comprehensive_income"):
            t["checks"] += _identity(t, "gross_profit", "GrossProfit", ["Revenue"], ["CostOfRevenue"], "warn")
            t["checks"] += _identity(t, "operating_income", "OperatingIncome", ["GrossProfit"], ["TotalOperatingExpenses"], "warn")
    # ---- across tables (same entity, matching period keys)
    by = defaultdict(list)
    for t in tables:
        by[t["statement"]].append(t)
    by["income_statement"] = by["income_statement"] + by["comprehensive_income"]
    for isn in by["income_statement"][:1]:
        ni = next(iter(_by_concept(isn).get("NetIncome", [])[::-1]), None)
        for cf in by["cash_flow"][:1]:
            cni = next(iter(_by_concept(cf).get("NetIncome", [])), None)
            if ni and cni:
                for k, v in ni["values"].items():
                    if k in cni["values"]:
                        cf["checks"].append(_chk("net_income_matches_cash_flow", _close(v, cni["values"][k]), cf, "warn", cni, k, expected=v, actual=cni["values"][k],
                                                 detail=f"income statement {isn['table_id']} vs cash flow"))
    for bs in by["balance_sheet"][:1]:
        cash = next(iter(_by_concept(bs).get("Cash", [])), None)
        for cf in by["cash_flow"][:1]:
            end = next(iter(_by_concept(cf).get("CashEnding", [])[::-1]), None)
            if cash and end:
                for k, v in cash["values"].items():
                    if k in end["values"]:
                        cf["checks"].append(_chk("cash_end_covers_balance_sheet_cash", end["values"][k] >= v - 1, cf, "warn", end, k, expected=v, actual=end["values"][k],
                                                 detail="cash at end of period (incl. restricted cash) ≥ balance-sheet cash"))
    for eq in [t for t in by["equity_statement"] if t.get("basis") != "parent"][:1]:           # equity statement vs balance sheet / income statement
        comps = [c for c in eq["columns"] if c["measure"] == "component"]
        tot = comps[-1] if comps else None
        closing = [r for r in eq["rows"] if re.match(r"\s*(balance|saldo)\b", r["label"] or "", re.I) and tot and tot["key"] in r["values"]]
        for bs in by["balance_sheet"][:1]:
            te = next(iter(_by_concept(bs).get("TotalEquity", [])[::-1]), None)
            if te and closing:
                vals = set(te["values"].values())
                last = closing[0 if len(closing) == 1 else 0]
                for r in closing:
                    v = r["values"][tot["key"]]
                    if any(_close(v, x) for x in vals):
                        eq["checks"].append(_chk("equity_matches_balance_sheet", True, eq, "warn", r, tot["key"], expected=v, actual=v, detail=f"closing total equity found on {bs['table_id']}"))
                if not any(_close(r["values"][tot["key"]], x) for r in closing for x in vals):
                    eq["checks"].append(_chk("equity_matches_balance_sheet", False, eq, "warn", last, tot["key"], expected=list(vals)[0] if vals else None, actual=last["values"][tot["key"]],
                                             detail=f"no closing balance equals total equity on {bs['table_id']}"))
    tot = {"pass": 0, "fail": 0}
    for t in tables:
        p = sum(c["status"] == "pass" for c in t["checks"])
        f = len(t["checks"]) - p
        graded = [r for r in t["rows"] if r["kind"] != "section"]
        t["quality"] = {"checks_passed": p, "checks_failed": f, "score": round(p / (p + f), 3) if p + f else None,
                        "concept_coverage": round(sum(1 for r in graded if r["concept"]) / len(graded), 3) if graded else None}
        tot["pass"] += p
        tot["fail"] += f
    doc["summary"]["checks"] = tot
    return doc["summary"]
