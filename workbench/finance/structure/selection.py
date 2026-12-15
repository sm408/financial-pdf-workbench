"""Choose the primary statement tables and demote stray look-alikes."""

import re
from workbench.finance import concepts
from workbench.finance import i18n


STATEMENT_WORDS = re.compile(r"statements?\b|laporan|bilanz|balance sheet|financial position|posisi keuangan", re.I)

# --- which table is THE balance sheet / income statement / ... of the report -------------------------------------------------------------
_NOUN = (r"balance sheets?|statements? of (?:consolidated )?(?:financial (?:position|condition)|(?:comprehensive )?(?:income|loss|operations|earnings|profit)|cash flows?|"
         r"changes in|stockholders|shareholders|equity|redeemable|net assets)|income statements?|cash flows? statements?|profit and loss|"
         r"laporan (?:posisi keuangan|laba|arus kas|perubahan ekuitas|penghasilan komprehensif)|\w*bilanz|gewinn- und verlustrechnung|kapitalflussrechnung|"
         r"compte de r[ée]sultat|tableau des flux|bilan\b|financial (?:position|condition)|资产负债表|利润表|损益表|现金流量表|所有者权益变动表|股东权益变动表|综合收益表")
STRONG_TITLE = re.compile(r"^\W*(?:\S+\s+){0,7}?\S*?(?:" + _NOUN + "|" + i18n.TITLE_NOUNS + ")", re.I)
WEAK_TITLE_CJK = re.compile(r"関係|参考|注記|セグメント|経営指標|附注|附註|注释|註釋|주석|부문")
WEAK_TITLE = re.compile(r"\b(?:were|was|are|is|as follows|following|included in|in the (?:consolidated|accompanying)|summary|selected|highlights?|supplemental|"
                        r"reconciliation|quarterly|segments?|pro ?forma|analysis|discussion|components of|details?|schedules?|information|key)\b", re.I)


def _stmt_score(t, near=0.0):
    """How much a table looks like THE primary statement of its kind: a statement title (not a sentence or an MD&A heading), plenty of figure rows,
    totals, standard line items, a statement printed over several pages, and sitting among the other statements."""
    title = (t.get("title") or "").strip()
    nv = sum(1 for r in t["rows"] if r["values"])
    weak = bool(WEAK_TITLE.search(title) or WEAK_TITLE_CJK.search(title))
    strong = bool(STRONG_TITLE.match(title)) and not weak and len(title) <= 140
    cov = sum(1 for r in t["rows"] if r.get("concept")) / max(1, len(t["rows"]))
    s = min(nv, 60) / 60 * 3 + (0.7 if any(r["kind"] == "total" for r in t["rows"]) else 0) + min(cov, 0.5) * 3 + (1.0 if len(t.get("pages") or []) > 1 else 0)
    s += 3.5 if strong else (-3.0 if weak else 0.0)
    if nv < 6:
        s -= 2.5
    return s + near, strong, nv, cov


STMT_NAME = {"BS": "balance_sheet", "IS": "income_statement", "CI": "comprehensive_income", "CF": "cash_flow", "EQ": "equity_statement"}


def _find_anchor(tables, a):
    """The table a mark points at: same page, then the same title signature, then the same position on the page."""
    on = [t for t in tables if t["page"] == a.get("page") or a.get("page") in (t.get("pages") or [])]
    both = [t for t in on if t["anchor"]["sig"] == a.get("sig") and t["anchor"]["ord"] == a.get("ord")]
    same_sig = [t for t in on if t["anchor"]["sig"] == a.get("sig")]
    same_pos = [t for t in on if t["anchor"]["ord"] == a.get("ord")]
    return (both or same_sig or same_pos or [None])[0]


def demote_strays(tables, marks=None):
    """Only the real statements keep the standard BS/IS/CI/CF/EQ ids.  For each kind (and basis) the best-scoring table is THE statement; a further
    table stays a statement (-2, -3) only if it has a statement title of its own and real substance; everything else (an MD&A summary, a note that
    quotes a statement, a sentence fragment) becomes an ordinary table.  A statement whose title was not recognised is promoted when nothing
    better exists and its content is unmistakable."""
    forced, banned = {}, set()
    for op in marks or []:                                       # the user's word beats the scoring; later marks of the same table win
        t = _find_anchor(tables, op.get("anchor") or {})
        if t is None:
            continue
        forced.pop(id(t), None)
        banned.discard(id(t))
        t.pop("mark", None)
        if op.get("as") in STMT_NAME:
            forced[id(t)] = op["as"]
            t["mark"] = op["as"]
        elif op.get("as") in ("note", "ignore"):
            banned.add(id(t))
            t["mark"] = op["as"]
    groups, latent = {}, {}
    for t in tables:
        if id(t) in banned:
            t["statement"] = "table"
            continue
        if id(t) in forced and t["columns"]:
            t["statement"] = STMT_NAME[forced[id(t)]]
            t["_forced"] = True
            groups.setdefault((forced[id(t)], t.get("basis")), []).append(t)
            continue
        if t["statement"] != "table":
            if not t["columns"]:
                t["statement"] = "table"
                continue
            groups.setdefault((concepts.statement_code(t["statement"]), t.get("basis")), []).append(t)
        elif t.get("statement_hint") not in (None, "table") and t["columns"]:
            code = concepts.statement_code(t["statement_hint"])
            sc = _stmt_score(t)
            if code and not (t.get("title") or "").strip():
                latent.setdefault((code, t.get("basis")), []).append(t)
            if code and sc[2] >= 20 and sc[3] >= 0.25 and not WEAK_TITLE.search(t.get("title") or ""):
                t["_latent"] = True                              # a big, line-item-rich table whose title was cut off ('FINANCIAL POSITION'): it competes too
                groups.setdefault((code, t.get("basis")), []).append(t)
    firsts = [max((_stmt_score(t) for t in g if _stmt_score(t)[1]), default=None, key=lambda x: x[0]) for (c, b), g in groups.items() if b is None]
    pages = sorted(t["page"] for (c, b), g in groups.items() if b is None for t in g if _stmt_score(t)[1] and _stmt_score(t)[0] >= 4)
    centre = pages[len(pages) // 2] if pages else None
    if centre is not None:                                       # statements far from the main cluster, beside parent-company tables, are the parent's
        pp = [t["page"] for g in groups.values() for t in g if t.get("basis") == "parent"]
        for g in list(groups.values()):
            for t in g:
                if t.get("basis") is None and not t.get("_forced") and abs(t["page"] - centre) > 40 and any(abs(t["page"] - q) <= 8 for q in pp):
                    t["basis"] = "parent"
        regroup = {}
        for (c, b), g in groups.items():
            for t in g:
                regroup.setdefault((c, t.get("basis")), []).append(t)
        groups = regroup
    for key, g in groups.items():
        pinned = sorted((t for t in g if t.get("_forced")), key=lambda t: t["page"])
        if pinned:                                               # marked by the user: THE statement; the look-alikes become ordinary tables
            pinned[0]["_primary"] = True
            for t in g:
                if not t.get("_forced") and not t.get("_latent"):
                    t["statement"] = "table"
            continue

        def near(t):
            if centre is None:
                return 0.0
            d = abs(t["page"] - centre)
            return 3.0 if d <= 12 else (-2.5 if d > 60 else 0.0)
        scored = sorted(((_stmt_score(t, near(t)), t) for t in g), key=lambda x: (-x[0][0], x[1]["page"]))
        (s0, strong0, nv0, cov0), best = scored[0]
        if (strong0 and nv0 >= 3) or (nv0 >= 8 and cov0 >= 0.15):
            best["_primary"] = True
            keep = {id(best)}
            cons = lambda x: bool(re.search(r"consolidated|konsolidasi", x.get("title") or "", re.I))
            for (s, strong, nv, cov), t in scored[1:]:
                # a statement set of the other kind (consolidated vs. company-only) is a second set, not a look-alike: it gets more slack
                if strong and nv >= 8 and s >= s0 - (8.0 if cons(t) != cons(best) else 3.0):
                    keep.add(id(t))                              # a second statement of the same kind with a real title (e.g. a restated or interim set)
        else:
            keep = set()
        for t in g:
            if id(t) in keep:
                if t.get("_latent"):
                    t["statement"] = t["statement_hint"]
            elif not t.get("_latent"):
                t["statement"] = "table"
    for key, g in latent.items():
        if any(t.get("_primary") for t in groups.get(key, [])) or any(t["statement"] != "table" and (concepts.statement_code(t["statement"]), t.get("basis")) == key for t in tables):
            continue
        cands = sorted(((_stmt_score(t), t) for t in g if sum(1 for r in t["rows"] if r["values"]) >= 12), key=lambda x: (-x[0][0], x[1]["page"]))
        for (s, strong, nv, cov), t in cands[:1]:
            if cov >= 0.2 and len(t["columns"]) >= 2:
                t["statement"] = t["statement_hint"]
                t["_primary"] = True
    return tables
