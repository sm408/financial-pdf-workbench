"""Cross-check parsed statements against the company's XBRL facts published by the SEC (US filers).

check(doc, facts) compares every primary-statement line that has a standard concept with the value the company tagged in XBRL for the same period end.
facts = SEC "companyfacts" JSON (https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json), fetched with fetch_facts(cik) using the Settings contact.
A difference is either a parsing error or a restated figure; both deserve a look.
"""
import datetime
import json
import os
import time

from workbench.core import db

TAGS = {
    "Revenue": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet", "RevenueFromContractWithCustomerIncludingAssessedTax"],
    "CostOfRevenue": ["CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold"],
    "GrossProfit": ["GrossProfit"],
    "OperatingIncome": ["OperatingIncomeLoss"],
    "IncomeBeforeTax": ["IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
                        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"],
    "IncomeTaxExpense": ["IncomeTaxExpenseBenefit"],
    "NetIncome": ["NetIncomeLoss", "ProfitLoss"],
    "ResearchAndDevelopment": ["ResearchAndDevelopmentExpense"],
    "SellingGeneralAdministrative": ["SellingGeneralAndAdministrativeExpense"],
    "InterestExpense": ["InterestExpense"],
    "Cash": ["CashAndCashEquivalentsAtCarryingValue", "Cash"],
    "ShortTermInvestments": ["ShortTermInvestments", "MarketableSecuritiesCurrent"],
    "AccountsReceivable": ["AccountsReceivableNetCurrent"],
    "Inventory": ["InventoryNet"],
    "TotalCurrentAssets": ["AssetsCurrent"],
    "PropertyPlantEquipment": ["PropertyPlantAndEquipmentNet"],
    "TotalAssets": ["Assets"],
    "TotalCurrentLiabilities": ["LiabilitiesCurrent"],
    "TotalLiabilities": ["Liabilities"],
    "TotalEquity": ["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
    "TotalLiabilitiesAndEquity": ["LiabilitiesAndStockholdersEquity"],
    "NetCashOperating": ["NetCashProvidedByUsedInOperatingActivities"],
    "NetCashInvesting": ["NetCashProvidedByUsedInInvestingActivities"],
    "NetCashFinancing": ["NetCashProvidedByUsedInFinancingActivities"],
    "DividendsPaid": ["PaymentsOfDividends", "PaymentsOfDividendsCommonStock"],
    "DepreciationAmortization": ["DepreciationDepletionAndAmortization", "DepreciationAndAmortization"],
}
_SIGN_FREE = {"CostOfRevenue", "IncomeTaxExpense", "InterestExpense", "DividendsPaid", "SellingGeneralAdministrative", "ResearchAndDevelopment"}   # printed negative, tagged positive


def fetch_facts(cik, force=False):
    """Company facts, cached for a day."""
    from workbench import ingest
    path = os.path.join(db.CACHE, f"companyfacts_{cik}.json")
    if force or not os.path.exists(path) or time.time() - os.path.getmtime(path) > 86400:
        data = ingest.sec_get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json", timeout=120)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _index(facts):
    out = {}
    for ns in (facts.get("facts") or {}).values():
        for tag, body in ns.items():
            for unit, items in (body.get("units") or {}).items():
                for it in items:
                    out.setdefault(tag, []).append({**it, "unit": unit})
    return out


def _days(a, b):
    return (datetime.date.fromisoformat(b) - datetime.date.fromisoformat(a)).days


def check(doc, facts, rel=0.002):
    """-> {summary, results[]}. One result per (line, period) that has an XBRL counterpart."""
    idx = _index(facts)
    results = []
    for t in doc["tables"]:
        if t["statement"] == "table" or t.get("basis") == "parent":
            continue
        mult = t.get("multiplier") or 1
        cols = {c["key"]: c for c in t["columns"] if c.get("period") and c["measure"] == "value"}
        for r in t["rows"]:
            tags = TAGS.get(r.get("concept") or "")
            if not tags or r["kind"] == "section":
                continue
            for k, v in r["values"].items():
                c = cols.get(k)
                if not c:
                    continue
                end = c["period"]
                span = {"FY": (340, 380), "Q": (80, 100), "H": (170, 195), "9M": (260, 285)}.get(c["period_type"])
                cands = []
                for tag in tags:
                    for it in idx.get(tag, []):
                        if it["end"] != end or it["unit"] != "USD":
                            continue
                        if c["period_type"] == "instant":
                            if it.get("start"):
                                continue
                        elif span and it.get("start") and span[0] <= _days(it["start"], end) <= span[1]:
                            pass
                        else:
                            continue
                        cands.append((tag, it))
                if not cands:
                    continue
                tag, it = sorted(cands, key=lambda x: (x[1].get("filed") or ""), reverse=True)[0]
                ours = v * mult
                theirs = float(it["val"])
                if r["concept"] in _SIGN_FREE:
                    ours, theirs = abs(ours), abs(theirs)
                ok = abs(ours - theirs) <= max(mult, rel * max(abs(ours), abs(theirs)))
                results.append({"table_id": t["table_id"], "row_id": r["row_id"], "label": r["label"], "concept": r["concept"], "period": k, "end": end,
                                "ours": ours, "xbrl": theirs, "diff": round(ours - theirs, 2), "status": "pass" if ok else "fail", "tag": tag,
                                "form": it.get("form"), "filed": it.get("filed"), "accn": it.get("accn")})
    p = sum(1 for x in results if x["status"] == "pass")
    return {"summary": {"compared": len(results), "match": p, "differ": len(results) - p,
                        "entity": facts.get("entityName"), "cik": facts.get("cik")}, "results": results}
