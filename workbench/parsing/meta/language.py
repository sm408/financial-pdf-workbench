"""Lightweight language detection for statements and OCR language selection."""

import re
from collections import Counter


# ----------------------------------------------------------------------------- language
STOP = {
    "en": "the of and to in is that for with as by on at from this are was be or an which have has not its it their we our".split(),
    "de": "der die das und von für mit auf den dem des ist im zu nicht eine sich als auch bei werden wurde nach über oder aus wir".split(),
    "fr": "le la les des de du et en un une pour que dans est sur par au aux avec ce qui sont ses été nous plus pas cette".split(),
    "es": "el la los las de del y en un una por que con para es se su al como más sus este esta fue han entre sobre".split(),
    "it": "il lo la i gli le di del della e in un una per che con è si sono non al come più suo nel dei delle anche".split(),
    "pt": "o a os as de do da e em um uma para que com é se não por mais como dos das foi são seu ao pelo".split(),
    "nl": "de het een en van in is dat op te voor met zijn niet aan er als ook door bij om worden werd naar tot".split(),
    "sv": "och i att det som en är på för med av den till inte om har de ett var men från vi sig".split(),
    "pl": "i w z na do się nie to że jest o jak przez dla po od oraz lub który roku za przy".split(),
    "tr": "ve bir bu için ile de da olarak daha çok en gibi olan ise kadar her ancak yıl veya".split(),
    "id": "dan yang di dengan untuk dari dalam pada ini adalah tidak akan atau juga oleh telah sebagai".split(),
}
LANG_NAME = {"en": "English", "de": "German", "fr": "French", "es": "Spanish", "it": "Italian", "pt": "Portuguese", "nl": "Dutch",
             "sv": "Swedish", "pl": "Polish", "tr": "Turkish", "id": "Indonesian", "zh-Hans": "Chinese (Simplified)",
             "zh-Hant": "Chinese (Traditional)", "ja": "Japanese", "ko": "Korean", "ru": "Russian", "ar": "Arabic", "he": "Hebrew",
             "hi": "Hindi", "th": "Thai", "el": "Greek"}
SCRIPTS = [("han", 0x4E00, 0x9FFF), ("hiragana", 0x3040, 0x309F), ("katakana", 0x30A0, 0x30FF), ("hangul", 0xAC00, 0xD7AF),
           ("cyrillic", 0x0400, 0x04FF), ("arabic", 0x0600, 0x06FF), ("hebrew", 0x0590, 0x05FF), ("devanagari", 0x0900, 0x097F),
           ("thai", 0x0E00, 0x0E7F), ("greek", 0x0370, 0x03FF)]
SIMPLIFIED, TRADITIONAL = set("资产负债务为与会实际东业务经济产开关"), set("資產負債務為與會實際東業務經濟產開關")


def detect_language(text):
    """Detect the primary language, scripts and text direction of a text."""
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return {"primary": None, "name": None, "confidence": 0, "scripts": {}, "distribution": [], "rtl": False, "multilingual": False}
    sc = Counter()
    for c in letters:
        o = ord(c)
        for name, lo, hi in SCRIPTS:
            if lo <= o <= hi:
                sc[name] += 1
                break
        else:
            sc["latin"] += 1
    total = sum(sc.values())
    scripts = {k: round(v / total, 3) for k, v in sc.most_common()}
    dist = []
    latin = sc["latin"]
    if latin:
        toks = re.findall(r"[^\W\d_]+", text.lower())[:30000]
        counts = Counter(toks)
        score = {l: sum(counts[w] for w in set(ws)) for l, ws in STOP.items()}
        s = sum(score.values()) or 1
        dist += [(l, latin / total * v / s) for l, v in score.items() if v]
    han, kana = sc["han"], sc["hiragana"] + sc["katakana"]
    if han or kana:
        if kana > 0.1 * (han + kana):
            dist.append(("ja", (han + kana) / total))
        elif sc["hangul"] > han * 0.3:
            dist.append(("ko", (han + sc["hangul"]) / total))
        else:
            simp, trad = sum(c in SIMPLIFIED for c in text), sum(c in TRADITIONAL for c in text)
            dist.append(("zh-Hant" if trad > simp else "zh-Hans", han / total))
    for name, code in (("hangul", "ko"), ("cyrillic", "ru"), ("arabic", "ar"), ("hebrew", "he"), ("devanagari", "hi"), ("thai", "th"), ("greek", "el")):
        if sc[name] and not (code == "ko" and any(d[0] == "ko" for d in dist)):
            dist.append((code, sc[name] / total))
    dist.sort(key=lambda d: -d[1])
    top = dist[0] if dist else (None, 0)
    second = dist[1][1] if len(dist) > 1 else 0
    return {"primary": top[0], "name": LANG_NAME.get(top[0]), "confidence": round(top[1] / (top[1] + second), 2) if top[1] else 0,
            "scripts": scripts, "distribution": [{"code": c, "name": LANG_NAME.get(c, c), "share": round(s, 3)} for c, s in dist[:4] if s > 0.01],
            "rtl": top[0] in ("ar", "he"), "multilingual": bool(second and second > 0.25 * top[1])}
