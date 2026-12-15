import pymupdf as fitz
import sys
out = sys.argv[1]
doc = fitz.open(); p = doc.new_page()
p.insert_text((50, 50), "ACME Corp - Annual Report 2025", fontsize=22, fontname="hebo")
p.insert_text((50, 80), "Consolidated Results", fontsize=14, fontname="hebo")
p.insert_textbox(fitz.Rect(50, 90, 545, 150), "Revenue grew 12% year over year driven by strong demand across all segments. Operating margin improved to 18.4%.", fontsize=10)
rows = [["Item","FY2025","FY2024"],["Revenue","1,200.5","1,071.2"],["COGS","(700.0)","(650.3)"],["Net income","220.4","180.9"]]
x0, y0, cw, rh = 50, 170, 120, 22
for r, row in enumerate(rows):
    for c, v in enumerate(row):
        rect = fitz.Rect(x0+c*cw, y0+r*rh, x0+(c+1)*cw, y0+(r+1)*rh)
        p.draw_rect(rect, width=0.7)
        p.insert_text((rect.x0+4, rect.y1-6), v, fontsize=10)
p.insert_text((50, 290), "Balance sheet (no ruling lines)", fontsize=14, fontname="hebo")
rows2 = [["Assets","2025","2024"],["Cash","450.0","300.5"],["Receivables","310.2","280.9"],["Inventory","150.7","160.1"],["Total","910.9","741.5"]]
for r, row in enumerate(rows2):
    for c, v in enumerate(row):
        p.insert_text((50+c*150, 315+r*18), v, fontsize=10)
pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0,0,120,80), False); pix.set_rect(pix.irect, (200,60,60))
p.insert_image(fitz.Rect(50, 430, 250, 560), pixmap=pix)
p.insert_text((50, 820), "Page 1 - Confidential", fontsize=8)
doc.save(out)
# scanned variant: rasterize page into image-only PDF
img = p.get_pixmap(dpi=200); d2 = fitz.open(); q = d2.new_page()
q.insert_image(q.rect, pixmap=img); d2.save(out.replace(".pdf", "_scan.pdf"))
