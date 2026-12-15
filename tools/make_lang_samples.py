"""Generate small German / French / Chinese financial-report PDFs (plus a scanned German one) for language tests."""
import sys

import pymupdf

out = sys.argv[1] if len(sys.argv) > 1 else "tests/fixtures/lang"
import os
os.makedirs(out, exist_ok=True)

SAMPLES = {
    "de": dict(font="helv", title="Musterwerke AG", sub="Konzernbilanz zum 31. Dezember 2024", unit="(in Mio. EUR)",
               cols=["31.12.2024", "31.12.2023"], head=["Aktiva", ""],
               rows=[("Immaterielle Vermögenswerte", "1.234,5", "1.180,2"), ("Sachanlagen", "8.456,0", "8.102,7"), ("Vorräte", "2.310,8", "2.455,1"),
                     ("Forderungen aus Lieferungen und Leistungen", "(310,4)", "1.920,6"), ("Zahlungsmittel", "985,3", "1.104,9"), ("Bilanzsumme", "14.297,0", "14.763,5")],
               extra=["Musterwerke AG, Hauptsitz: Musterstraße 12, 80331 München, Deutschland", "Telefon: +49 89 1234567   E-Mail: ir@musterwerke.de",
                      "Der Konzern erstellt seinen Abschluss nach IFRS für das Geschäftsjahr zum 31. Dezember 2024 in Millionen Euro."]),
    "fr": dict(font="helv", title="Société Exemple S.A.", sub="Bilan consolidé au 31 décembre 2024", unit="(en millions d'euros)",
               cols=["2024", "2023"], head=["Actif", ""],
               rows=[("Immobilisations incorporelles", "1 234", "1 180"), ("Immobilisations corporelles", "8 456", "8 102"), ("Stocks", "2 310", "2 455"),
                     ("Clients et comptes rattachés", "1 920", "1 875"), ("Trésorerie", "985", "1 104"), ("Total de l'actif", "14 905", "14 716")],
               extra=["Société Exemple S.A., siège social : 12 rue de la Paix, 75002 Paris, France", "Téléphone : +33 1 23 45 67 89",
                      "Les comptes sont présentés en euros, pour l'exercice clos le 31 décembre 2024, en millions d'euros."]),
    "zh": dict(font="china-s", title="示例股份有限公司", sub="合并资产负债表", unit="单位：人民币万元",
               cols=["2024年12月31日", "2023年12月31日"], head=["项目", ""],
               rows=[("货币资金", "123,456", "110,200"), ("应收账款", "88,120", "79,310"), ("存货", "45,990", "50,420"), ("固定资产", "230,870", "225,010"),
                     ("资产总计", "488,436", "464,940")],
               extra=["公司地址：北京市朝阳区建国路88号，100022", "电话：+86 10 8888 6666", "本公司以人民币列报，截至2024年12月31日止年度。"]),
}


def build(code, s, path):
    doc = pymupdf.open()
    p = doc.new_page()
    fn = s["font"]
    p.insert_text((50, 60), s["title"], fontsize=20, fontname=fn)
    p.insert_text((50, 88), s["sub"], fontsize=13, fontname=fn)
    p.insert_text((50, 108), s["unit"], fontsize=10, fontname=fn)
    x_lab, x_cols = 50, [330, 450]
    y = 140
    for c, x in zip(s["cols"], x_cols):
        p.insert_text((x + 60 - pymupdf.get_text_length(c, fn, 10), y), c, fontsize=10, fontname=fn)
    p.insert_text((x_lab, y), s["head"][0], fontsize=10, fontname=fn)
    y += 8
    for i, (lab, a, b) in enumerate(s["rows"]):
        top = y + i * 24
        if i % 2 == 0:
            p.draw_rect(pymupdf.Rect(40, top, 520, top + 24), color=None, fill=(0.88, 0.93, 1))
        p.insert_text((x_lab, top + 16), lab, fontsize=10, fontname=fn)
        for v, x in zip((a, b), x_cols):
            p.insert_text((x + 60 - pymupdf.get_text_length(v, fn, 10), top + 16), v, fontsize=10, fontname=fn)
    yy = y + len(s["rows"]) * 24 + 40
    for line in s["extra"]:
        p.insert_text((50, yy), line, fontsize=9, fontname=fn)
        yy += 16
    doc.save(f"{path}/{code}.pdf")
    if code == "de":  # same page as a scan, to test OCR with a language pack
        pix = p.get_pixmap(dpi=200)
        d2 = pymupdf.open()
        q = d2.new_page()
        q.insert_image(q.rect, pixmap=pix)
        d2.save(f"{path}/de_scan.pdf")


for code, s in SAMPLES.items():
    build(code, s, out)
print("written", sorted(os.listdir(out)))
