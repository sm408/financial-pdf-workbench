"""Label tokenisation and similarity scoring used to match breakdown rows to statement lines."""

import re

from .references import strip_refs


# ----------------------------------------------------------------------------------------------- labels
PHRASES = [(r"property,? plant (?:and|&) equipment|property (?:and|&) equipment|fixed assets?|aset tetap|premises (?:and|&) equipment|tangible assets?|\bppe\b", " ppe "),
           (r"cash (?:and|&) cash equivalents|cash (?:and|&) bank|kas (?:dan|&) setara kas|\bkas\b|\bcash\b|货币资金", " cash "),
           (r"accounts? receivables?|trade (?:and other )?receivables?|piutang usaha|receivables?|应收", " receivable "),
           (r"inventor(?:y|ies)|persediaan|存货", " inventory "),
           (r"borrowings?|loans?|pinjaman|\bdebts?\b|notes payable|借款", " borrowing "),
           (r"accounts? payables?|trade (?:and other )?payables?|utang usaha|hutang usaha|payables?|应付", " payable "),
           (r"accrued|accruals?|beban akrual", " accrual "),
           (r"intangibles?|goodwill|tak berwujud", " intangible "),
           (r"right[- ]of[- ]use|hak guna", " rou "),
           (r"leases?|sewa|leasing", " lease "),
           (r"deferred (?:income )?tax|pajak tangguhan|递延所得税", " deferredtax "),
           (r"income taxes?|taxes|taxation|\btax\b|pajak", " tax "),
           (r"provisions?|provisi|cadangan", " provision "),
           (r"revenues?|sales|pendapatan|penjualan|营业收入", " revenue "),
           (r"depreciation|amorti[sz]ation|penyusutan|amortisasi|折旧", " deprec "),
           (r"investments?|investasi|投资", " investment "),
           (r"employee|karyawan|imbalan|pensions?|post-?employment|retirement", " employee "),
           (r"construction in progress|aset dalam penyelesaian|在建工程", " cip "),
           (r"interest|bunga", " interest "),
           (r"restricted|dibatasi", " restricted ")]
STOP = set("the of and in on to for with from by at a an as due dan yang untuk pada di dari atas total jumlah net neto bersih current non lancar tidak note notes catatan "
           "detail details continued lanjutan year years period other others lain lainnya less plus balance balances".split())


def tokens(text):
    """Normalised token set for a label (phrases canonicalised, note references removed)."""
    s = " " + re.sub(r"\s+", " ", (text or "").lower()) + " "
    s = strip_refs(s).lower()
    for rx, canon in PHRASES:
        s = re.sub(rx, canon, s)
    out = set()
    for w in re.findall(r"[a-zÀ-ɏ一-鿿]{2,}", s):
        if w in STOP:
            continue
        w = re.sub(r"(ies)$", "y", w) if len(w) > 4 else w
        w = re.sub(r"(es|s)$", "", w) if len(w) > 4 and not w.endswith("ss") else w
        out.add(w)
    return out


def similarity(a, b):
    """Overlap score between two token sets, 0-1."""
    if not a or not b:
        return 0.0
    inter = len(a & b)
    return inter / min(len(a), len(b)) if inter else 0.0


TOTAL_RX = re.compile(r"\b(total|totals|jumlah|subtotal|sum of|carrying amounts?|net book value|net carrying|closing|balance at (?:the )?end|at (?:the )?end of|saldo akhir|"
                      r"ending balance|end of (?:the )?(?:year|period))\b|合计|总计|期末", re.I)
NEGATABLE = re.compile(r"^\s*(less|dikurangi|minus|allowance|accumulated|cadangan|provision|akumulasi|deduct|bagian|net of)\b|\(\s*less", re.I)
