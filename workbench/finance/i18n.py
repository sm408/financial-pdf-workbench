"""Language knowledge for financial statements, in one place.

Covers how the major reporting languages write negative numbers, statement titles, unit scales, dates and the handful of
line items the validation checks need: English, Japanese, Chinese (simplified / traditional), Korean, German, French, Spanish,
Portuguese, Italian, Dutch, Russian, Polish, Turkish, Indonesian, Vietnamese, Thai and Arabic.

The rest of the code imports from here; to support another language, extend the tables below and add a case to
tests/unit/test_multilingual.py.
"""

import datetime
import re
import unicodedata

# ------------------------------------------------------------------------------------------------ numbers
# Minus signs other than "-": Japanese / Korean triangles, the Unicode minus, figure dash, small hyphen-minus.
_MINUS = str.maketrans({"△": "-", "▵": "-", "−": "-", "‒": "-", "﹣": "-", "٬": ",", "٫": ".", "،": ","})
_FULLWIDTH = {c: c - 0xFEE0 for c in range(0xFF01, 0xFF5F)}          # ！..～ -> !..~ (digits, brackets, comma, minus, percent)
_FULLWIDTH[0x3000] = 0x20
_CUR_SUFFIX = re.compile(r"\s*(?:円|원|元|руб\.?|₽)$")


def numeric_text(s):
    """A printed figure in plain form, for recognising and converting it: '△4,960' -> '-4,960', '（1，234）' -> '(1,234)', '1.234-' -> '-1.234'.

    Only full-width characters and minus signs are folded (not full NFKC, which would read the footnote in "1,234¹" as a digit),
    so it is safe to call on any cell or word.
    A filled triangle is a minus in Japanese and Korean accounts but an "up" arrow in slide decks, so '▲5%' is left alone.
    """
    if not s:
        return s
    t = s.translate(_FULLWIDTH).strip().translate(_MINUS)
    if "▲" in t and "%" not in t:
        t = t.replace("▲", "-")
    t = _CUR_SUFFIX.sub("", t)
    m = re.fullmatch(r"(\d[\d.,\s'’]*)-", t)                       # trailing minus (German / SAP exports)
    return "-" + m[1].strip() if m else t


# Footnote marks glued to labels or figures: "貯金 ※3", "※2 1,129,192". Never eats the digits of a figure that follows.
_NOTE_MARK = re.compile(r"[※]\s*(?:\d{1,2}(?![\d,.])(?:\s*[,、]\s*\d{1,2}(?![\d,.]))*)?")


def strip_note_marks(text):
    """Remove Japanese-style footnote marks (※3) from a cell."""
    return re.sub(r"\s{2,}", " ", _NOTE_MARK.sub(" ", text)).strip() if "※" in text else text


# ------------------------------------------------------------------------------------------------ statement titles
# Appended to the Western patterns in financial.TITLES. CJK / Korean names are followed by look-aheads that reject notes about a
# statement ("貸借対照表関係" = notes to the balance sheet, "資产负债表项目" = balance-sheet line items).
_JA_NOT = r"(?!\s*(?:関係|計上額|価額|上|の|に|と|へ|を|（|\())"
_ZH_NOT = r"(?!\s*(?:项目|項目|日|中|附注|附註|的|）|\)))"
_KO_NOT = r"(?!\s*(?:상|에|의|일|과))"

TITLES = {
    "cash_flow": [
        rf"キャッシュ[・･\s]?フロー計算書{_JA_NOT}", rf"現金流量表{_ZH_NOT}", rf"现金流量表{_ZH_NOT}", rf"현금\s?흐름표{_KO_NOT}",
        r"отч[её]т о движении денежных средств", r"laporan arus kas", r"nakit akış(?:ı)? tablosu", r"przepływów pieniężnych",
        r"lưu chuyển tiền tệ", r"งบกระแสเงินสด", r"التدفقات? النقدية", r"demonstração dos fluxos",
    ],
    "balance_sheet": [
        rf"貸借対照表{_JA_NOT}", rf"財政状態計算書{_JA_NOT}", rf"資產負債表{_ZH_NOT}", rf"资产负债表{_ZH_NOT}", rf"財務狀況表{_ZH_NOT}", rf"财务状况表{_ZH_NOT}",
        rf"재무상태표{_KO_NOT}", rf"대차대조표{_KO_NOT}",
        r"бухгалтерский баланс", r"отч[её]т о финансовом положении", r"laporan posisi keuangan", r"\bneraca\b", r"finansal durum tablosu", r"\bbilanço\b",
        r"sprawozdanie z sytuacji finansowej", r"\bbilans\b", r"bảng cân đối kế toán", r"งบแสดงฐานะการเงิน", r"قائمة المركز المالي", r"الميزانية العمومية",
        r"situazione patrimoniale",
    ],
    "equity_statement": [
        r"株主資本等変動計算書", r"持分変動計算書", r"權益變動表", r"权益变动表", r"자본\s?변동표",
        r"отч[её]т об изменениях (?:в )?(?:собственном )?капитал", r"laporan perubahan ekuitas", r"özkaynak(?:lar)? değişim tablosu",
        r"zmian w kapitale", r"biến động vốn chủ sở hữu", r"การเปลี่ยนแปลงส่วนของ", r"التغيرات في حقوق (?:الملكية|المساهمين)",
    ],
    "comprehensive_income": [
        rf"包括利益計算書{_JA_NOT}", r"綜合(?:收益|損益)表", r"综合收益表", r"포괄\s?손익\s?계산서",
        r"отч[её]т о совокупном (?:доходе|финансовом результате)", r"penghasilan komprehensif", r"kapsamlı gelir tablosu",
        r"całkowitych dochodów", r"الدخل الشامل", r"กำไรขาดทุนเบ็ดเสร็จ",
    ],
    "income_statement": [
        rf"損益計算書{_JA_NOT}", r"利潤表", r"利润表", r"損益表", r"损益表", rf"손익\s?계산서{_KO_NOT}",
        r"отч[её]т о (?:прибылях и убытках|финансовых результатах)", r"laporan laba rugi", r"(?:kâr veya zarar|gelir) tablosu",
        r"rachunek zysków i strat", r"kết quả hoạt động kinh doanh", r"งบกำไรขาดทุน", r"قائمة (?:الدخل|الأرباح والخسائر)",
        r"demonstração dos resultados",
    ],
}
# One statement that covers profit or loss AND other comprehensive income is an income statement.
COMBINED_INCOME = r"損益計算書及び|損益及(?:其他)?(?:綜合|全面)|损益(?:表)?(?:及|和)其他综合|손익\s?및|прибыл\w+ (?:или|и) убытк\w+ и проч|laba rugi dan penghasilan"

# Nouns that make a line a real statement title (used when ranking candidate statements).
TITLE_NOUNS = (r"貸借対照表|損益計算書|包括利益計算書|変動計算書|キャッシュ[・･\s]?フロー計算書|財政状態計算書|资产负债表|資產負債表|利润表|利潤表|现金流量表|現金流量表|"
               r"权益变动表|權益變動表|綜合收益表|综合收益表|재무상태표|손익계산서|현금흐름표|자본변동표|"
               r"бухгалтерский баланс|отч[её]т о|laporan (?:posisi|laba|arus|perubahan)|tablosu|sprawozdanie z|rachunek|bảng cân đối|งบ|قائمة")

# Row labels that identify a statement when its title is missing.
LABEL_HINTS = {
    "balance_sheet": r"資産(?:の部)?合計|资产总计|資產總[計额額]|자산\s?총계|итого активов?|total do ativo|totale attivo|totaal activa|toplam varlıklar|aktywa razem|إجمالي (?:الموجودات|الأصول)",
    "cash_flow": r"営業活動によるキャッシュ|经营活动产生的现金|經營活動.*現金|영업활동.*현금흐름|операционной деятельности|atividades operacionais|attività operativ",
    "income_statement": r"経常収益|売上高|営業収益|营业收入|營業收入|매출액|выручка|receita líquida|ricavi",
}

# A row whose label starts or ends like this closes a sum.
TOTAL_LABEL = re.compile(r"(?:合計|合计|総計|总计|總計|합계|총계)\s*$|^\s*(?:小計|小计|소계)\s*$|^\s*(?:итого|всего|razem|toplam|jumlah|tổng cộng|รวม|إجمالي|مجموع|totale?\b|totaal)", re.I)

# ------------------------------------------------------------------------------------------------ unit scale
# Checked in order; the first pattern that matches a stretch of text names its scale.
SCALES = [
    ("trillions", r"兆円|조\s?원"),
    ("billions", r"十億円|십억\s?원|млрд\.?|\bmiliar(?:an)?\b|\bmilyar\b|\bmld\b|\bmiliardi\b|\bmiljard(?:en)?\b|\bbilh(?:ão|ões)\b|\btỷ (?:đồng|vnd)|مليار"),
    ("hundred-millions", r"億円|억\s?원|亿元|億元"),
    ("millions", r"百万円|百萬円|백만\s?원|百万元|百萬元|人民币百万|млн\.?|\bjutaan\b|\bjuta rupiah\b|\bmilyon\b|\bmln\b|\bmilhões\b|\bmilioni\b|\bmiljoenen\b|\btriệu (?:đồng|vnd)|ล้านบาท|(?:بملايين|مليون|ملايين)"),
    ("ten-thousands", r"万円|만\s?원|万元|萬元"),
    ("thousands", r"千円|천\s?원|千元|тыс\.?|\bribuan\b|\bbin (?:tl|türk)|\btys\.?|\bmilhares\b|\bmigliaia\b|\bduizend(?:en|tallen)?\b|\b(?:nghìn|ngàn) (?:đồng|vnd)|พันบาท|(?:بآلاف|آلاف|ألف)"),
    ("units", r"(?:単位|单位|單位|단위)\s*[:：(（]?\s*(?:円|元|원)"),
]
SCALE_MULT = {"trillions": 1e12, "billions": 1e9, "hundred-millions": 1e8, "millions": 1e6, "ten-thousands": 1e4, "thousands": 1e3, "units": 1}


def find_scales(text):
    """Every scale phrase in `text` as (scale, match), non-overlapping."""
    t, out, taken = unicodedata.normalize("NFKC", text), [], []
    for scale, pat in SCALES:
        for m in re.finditer(pat, t, re.I):
            if re.search(r"[\d一二三四五六七八九十百千万]\s*$", t[:m.start()]):
                continue                                  # "5,000億円": an amount in running text, not a unit declaration
            if not any(a < m.end() and m.start() < b for a, b in taken):
                taken.append((m.start(), m.end()))
                out.append((scale, m))
    return out


CURRENCY_WORDS = [(r"円", "JPY"), (r"원(?![가-힣])|대한민국 원", "KRW"), (r"руб", "RUB"), (r"\brupiah\b", "IDR"), (r"\bTL\b|türk lirası", "TRY"),
                  (r"\bzł\b|złot", "PLN"), (r"\bVND\b|đồng", "VND"), (r"บาท", "THB"), (r"ريال سعودي", "SAR"), (r"درهم", "AED"), (r"\breais\b|\bR\$", "BRL")]

# ------------------------------------------------------------------------------------------------ dates and periods
MONTHS = {}
for _i, _names in enumerate([
        "gennaio janeiro januari styczeń stycznia января январь ocak januar", "febbraio fevereiro februari luty lutego февраля февраль şubat",
        "marzo março maart marzec marca марта март mart maret", "aprile abril april kwiecień kwietnia апреля апрель nisan",
        "maggio maio mei maj maja мая май mayıs", "giugno junho juni czerwiec czerwca июня июнь haziran",
        "luglio julho juli lipiec lipca июля июль temmuz", "agosto augustus sierpień sierpnia августа август ağustos agustus",
        "settembre setembro september wrzesień września сентября сентябрь eylül", "ottobre outubro oktober październik października октября октябрь ekim",
        "novembre novembro november listopad listopada ноября ноябрь kasım nopember", "dicembre dezembro december grudzień grudnia декабря декабрь aralık desember"], 1):
    for _n in _names.split():
        MONTHS[_n] = _i

_YMD = [r"(?P<y>\d{4})\s*年\s*(?P<m>\d{1,2})\s*月\s*(?P<d>\d{1,2})\s*日", r"(?P<y>\d{4})\s*년\s*(?P<m>\d{1,2})\s*월\s*(?P<d>\d{1,2})\s*일",
        r"(?P<y>(?:19|20)\d{2})\s*[./]\s*(?P<m>\d{1,2})\s*[./]\s*(?P<d>\d{1,2})(?!\d)",
        r"ngày\s*(?P<d>\d{1,2})\s*tháng\s*(?P<m>\d{1,2})\s*năm\s*(?P<y>\d{4})"]


def _date(y, m, d):
    try:
        return datetime.date(int(y), int(m), int(d))
    except ValueError:
        return None


def dates_in(text):
    """Full dates written year-first (CJK, Korean, 2026.09.30) or Vietnamese style, in reading order."""
    t, found = unicodedata.normalize("NFKC", text or ""), []
    for pat in _YMD:
        for m in re.finditer(pat, t, re.I):
            d = _date(m["y"], m["m"], m["d"])
            if d:
                found.append((m.start(), d))
    return [d for _, d in sorted(found)]


# Period length named in a column header or on the cover. Half-year comes before year: 半年度 contains 年度, 中間連結会計期間 is not a year.
DURATION = [
    ("9M", r"第3四半期累計|3분기\s?누적|девять месяцев|9 месяцев|neun monate|neuf mois|nueve meses|nove meses|nove mesi|sembilan bulan"),
    ("H", r"中間|(?<!四)半期|半年|中期|上半年|반기|полугоди|шесть месяцев|6 месяцев|sechs monate|six mois|semestr|seis meses|sei mesi|zes maanden|enam bulan|altı aylık|sześć miesięcy|6 tháng"),
    ("Q", r"四半期|季度|季|분기|квартал|drei monate|trois mois|tres meses|três meses|tre mesi|drie maanden|tiga bulan|üç aylık|kwartał|\bquý\b|ไตรมาส"),
    ("FY", r"年度|事業年度|사업연도|당기|전기|отч[её]тный год|за год|tahun|yıl|rok obrotowy|năm tài chính"),
]


def period_end(text):
    """End date of the reporting period stated in CJK / Korean text ('自 2026年4月1日 至 2026年9月30日'), else None."""
    t = unicodedata.normalize("NFKC", text or "")
    ends = re.findall(r"(?:至|부터|～|〜|~)\s*(\d{4}\s*[年년.]\s*\d{1,2}\s*[月월.]\s*\d{1,2}\s*[日일]?)", t)
    best = {}
    for e in ends:
        for d in dates_in(e if re.search(r"[日일]", e) else e.replace("年", ".").replace("月", ".").replace("년", ".").replace("월", ".")):
            best[d] = best.get(d, 0) + 1
    if not best:
        return None
    top = max(best.values())
    return max(d for d, n in best.items() if n * 2 >= top)          # the current period: the latest of the frequently stated end dates


# ------------------------------------------------------------------------------------------------ document types (first page)
DOCTYPES = [
    (r"(?<!四)半期報告書|반기\s?보고서|半年度报告|半年度報告|中期报告|中期報告|промежуточн\w+ (?:отч[её]т|финансов)|halbjahres(?:finanz)?bericht|zwischenbericht|rapport (?:financier )?semestriel|informe semestral|relazione (?:finanziaria )?semestrale|relatório semestral|halfjaar(?:verslag|bericht)|raport półroczny|laporan (?:keuangan )?interim", "Interim / half-year report"),
    (r"四半期報告書|분기\s?보고서|季度报告|季度報告|квартальн\w+ отч[её]т|quartalsmitteilung|quartalsbericht|informe trimestral|relazione trimestrale|relatório trimestral|kwartaalbericht|raport kwartalny", "Quarterly report"),
    (r"有価証券報告書|사업\s?보고서|年度报告|年度報告|годов\w+ отч[её]т|jaarverslag|relatório anual|relazione finanziaria annuale|raport roczny|laporan tahunan|faaliyet raporu|báo cáo thường niên|รายงานประจำปี|التقرير السنوي", "Annual report"),
]

# ------------------------------------------------------------------------------------------------ line items the checks need
# concept -> regex on a label normalised by concepts.norm(). Only the totals and cash-flow lines that validation relies on.
CONCEPTS = [
    ("TotalLiabilitiesAndEquity", "BS", r"^負債\s?(?:及び|および)?\s?(?:純資産|資本)(?:の部)?\s?合計|^부채\s?(?:와|및)\s?자본\s?총계|^負債(?:及|和)(?:所有者|股東)?權益總[計额額]|^负债(?:和|及)(?:所有者|股东)权益(?:总计|合计)|^итого (?:капитала? и обязательств|обязательств и капитала?|пассивов?)|^total do passivo e|^totale (?:passivo e patrimonio|patrimonio netto e passivit)|^totaal (?:passiva|eigen vermogen en)|^toplam (?:kaynaklar|yükümlülükler ve özkaynaklar)|^pasywa razem|^razem pasywa|^jumlah liabilitas dan ekuitas|^إجمالي (?:المطلوبات|الالتزامات) وحقوق"),
    ("TotalAssets", "BS", r"^資産(?:の部)?\s?合計|^자산\s?총계|^資產總[計额額]|^资产(?:总计|合计)|^итого активов?|^total do ativo$|^totale attiv|^totaal activa|^toplam varlıklar|^aktywa razem|^razem aktywa|^إجمالي (?:الموجودات|الأصول)|^tổng (?:cộng )?tài sản|^รวมสินทรัพย์$"),
    ("TotalLiabilities", "BS", r"^負債(?:の部)?\s?合計|^부채\s?총계|^負債(?:總[計额額]|合計)|^负债(?:总计|合计)|^итого обязательств$|^total do passivo$|^totale passivit|^toplam yükümlülükler$|^zobowiązania razem|^إجمالي (?:المطلوبات|الالتزامات)$|^tổng nợ phải trả"),
    ("TotalEquity", "BS", r"^(?:純資産(?:の部)?|資本)\s?合計|^자본\s?총계|^(?:所有者|股東)?權益(?:總[計额額]|合計)|^(?:所有者|股东)权益(?:总计|合计)|^итого (?:собственн\w+ )?капитал|^total do patrimônio líquido|^totale (?:del )?patrimonio netto|^totaal eigen vermogen|^toplam özkaynaklar|^kapitał własny(?: razem)?$|^razem kapitał własny|^إجمالي حقوق (?:الملكية|المساهمين)|^tổng (?:cộng )?vốn chủ sở hữu"),
    ("NetCashOperating", "CF", r"^営業活動によるキャッシュ\s?フロー|^영업활동.*현금\s?흐름|^經營活動.*現金.*(?:淨額|净额)?|^经营活动.*现金流量净额|^чистые денежные (?:средства|потоки).*операционн|^caixa líquido.*operacion|^(?:flusso di cassa|disponibilità liquide nette).*operativ|^kasstroom uit operationele|^işletme faaliyetlerinden.*nakit|^przepływy.*działalności operacyjnej|^صافي (?:التدفقات )?النقد.*التشغيلية"),
    ("NetCashInvesting", "CF", r"^投資活動によるキャッシュ\s?フロー|^투자활동.*현금\s?흐름|^投資活動.*現金.*(?:淨額|净额)?|^投资活动.*现金流量净额|^чистые денежные (?:средства|потоки).*инвестиционн|^caixa líquido.*investimento|^(?:flusso di cassa|disponibilità liquide nette).*investiment|^kasstroom uit investerings|^yatırım faaliyetlerinden.*nakit|^przepływy.*działalności inwestycyjnej|^صافي (?:التدفقات )?النقد.*الاستثمارية"),
    ("NetCashFinancing", "CF", r"^財務活動によるキャッシュ\s?フロー|^재무활동.*현금\s?흐름|^(?:籌資|融資)活動.*現金.*(?:淨額|净额)?|^筹资活动.*现金流量净额|^чистые денежные (?:средства|потоки).*финансов|^caixa líquido.*financiamento|^(?:flusso di cassa|disponibilità liquide nette).*finanzi|^kasstroom uit financierings|^finansman faaliyetlerinden.*nakit|^przepływy.*działalności finansowej|^صافي (?:التدفقات )?النقد.*التمويلية"),
    ("NetChangeInCash", "CF", r"^現金及び現金同等物(?:の)?増減額|^현금\s?및\s?현금성\s?자산의\s?(?:순)?증[가감]|^現金及現金等價物.*(?:淨增加|淨減少|變動)|^现金及现金等价物.*净增加|^чистое (?:увеличение|изменение|уменьшение).*денежн|^(?:aumento|variação) líquid.*caixa|^(?:variazione|incremento) nett.*disponibilità|^nakit ve nakit benzerlerindeki.*değişim|^zmiana stanu środków pieniężnych"),
    ("CashBeginning", "CF", r"^現金及び現金同等物の期首残高|^기초.*현금|^期初現金|^期初现金|денежн.*на начало|caixa.*início do|disponibilità.*inizio|dönem başı nakit|środki pieniężne na początek"),
    ("CashEnding", "CF", r"^現金及び現金同等物の(?:中間|四半期)?期末残高|^(?:반)?기말.*현금|^期末現金|^期末现金|денежн.*на конец|caixa.*(?:final|fim) do|disponibilità.*fine|dönem sonu nakit|środki pieniężne na koniec"),
    ("Revenue", "IS", r"^(?:経常収益|売上高|営業収益)$|^매출액$|^(?:營業收入|收入)$|^выручка$|^receita(?: líquida)?$|^ricavi$|^hasılat$|^przychody ze sprzedaży$"),
    ("IncomeBeforeTax", "IS", r"^税金等調整前(?:中間|四半期)?(?:当期)?純(?:利益|損失)|^법인세비용차감전|^除稅前(?:溢利|利潤)|^прибыль до налогообложения|^lucro antes d|^utile (?:ante|prima delle) impost|^vergi öncesi|^zysk przed opodatkowaniem"),
    ("NetIncome", "IS", r"^(?:中間|四半期)?(?:当期)?純(?:利益|損失)(?:又は.*)?$|^(?:당기|반기|분기)순이익|^(?:期內|本期)(?:溢利|利潤)$|^чистая прибыль|^lucro líquido|^utile (?:\(perdita\) )?netto|^nettowinst|^net dönem kârı|^zysk netto"),
    ("TotalComprehensiveIncome", "CI", r"^(?:中間|四半期)?包括利益$|^총포괄(?:손)?이익|^綜合(?:收益|損益)總額|^综合收益总额|^итого совокупн"),
]

# Rows that explain the gap between the three activity totals and the net change in cash.
FX_LABEL = r"exchange rate|kurs|currency|wechselkurs|effect of|換算差額|환율|汇率|匯率|курсов|cambi|taux de change|tipo de cambio"
