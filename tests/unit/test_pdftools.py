"""Tests for pdftools. Run:  python tests/unit/test_pdftools.py"""
import io
import os
import sys

import pymupdf

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from workbench.parsing import pdf_tools as T  # noqa: E402


def make(n=6, numbers=None, size=(595, 842), text="Body text of page"):
    d = pymupdf.open()
    for i in range(n):
        p = d.new_page(width=size[0], height=size[1])
        p.insert_text((72, 100), f"{text} #{i + 1}", fontsize=14)
        if numbers is not None and numbers[i] is not None:
            p.insert_text((size[0] / 2, size[1] - 30), str(numbers[i]), fontsize=10)
    return d


def tags(doc):
    return [int(pg.get_text().split("#")[1].split()[0]) for pg in doc if "#" in pg.get_text()]


def locked(pw="s3cret", owner="own"):
    return make(3).tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=pw, owner_pw=owner)


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        check.failed += 1


check.failed = 0


def raises(exc, fn):
    try:
        fn()
    except exc:
        return True
    except Exception as e:
        print("   unexpected", type(e).__name__, e)
    return False


# ---- passwords
data = locked()
check("locked pdf is detected", T.info(data)["needs_password"] and T.info(data)["pages"] is None)
check("no password -> PasswordRequired", raises(T.PasswordRequired, lambda: T.open_pdf(data)))
check("wrong password -> WrongPassword", raises(T.WrongPassword, lambda: T.open_pdf(data, "nope")))
check("right password opens", T.open_pdf(data, "s3cret").page_count == 3)
plain, was = T.unlock(data, "s3cret")
check("unlock strips the password", not T.info(plain)["needs_password"] and not T.info(plain)["encrypted"] and was["had_password"])
check("unlocked file keeps its pages", T.open_pdf(plain).page_count == 3)
restricted = make(2).tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="", owner_pw="own", permissions=pymupdf.PDF_PERM_PRINT)
check("restricted (owner-only) file is flagged", T.info(restricted)["restricted"])
free, _ = T.unlock(restricted)
check("unlock removes restrictions", not T.info(free)["restricted"] and not T.info(free)["encrypted"])
prot = T.protect(plain, "pw1")
check("protect adds a password", T.info(prot)["needs_password"] and T.open_pdf(prot, "pw1").page_count == 3)

# ---- page specs
check("spec ranges", T.parse_pages("1,3-4,6-end", 8) == [0, 2, 3, 5, 6, 7])
check("spec odd/even/last", T.parse_pages("odd", 5) == [0, 2, 4] and T.parse_pages("even", 5) == [1, 3] and T.parse_pages("last", 5) == [4])
check("spec out of range", raises(T.PdfToolsError, lambda: T.parse_pages("9", 5)))

# ---- delete / keep / reorder / reverse / rotate
d = make(6); T.delete_pages(d, "2,5-6")
check("delete pages", tags(d) == [1, 3, 4])
check("can't delete everything", raises(T.PdfToolsError, lambda: T.delete_pages(make(2), "all")))
d = make(5); T.reorder(d, [5, 1, 1, 3])
check("reorder (+ duplicate)", tags(d) == [5, 1, 1, 3])
d = make(4); T.reverse(d)
check("reverse", tags(d) == [4, 3, 2, 1])
d = make(4); T.rotate_pages(d, "odd", 90); T.rotate_pages(d, "1", 90)
check("rotate", [p.rotation for p in d] == [180, 0, 90, 0])
d = make(3); T.duplicate_pages(d, "2")
check("duplicate", tags(d) == [1, 2, 2, 3])
d = make(3); T.insert_blank(d, after=1, count=2)
check("insert blank", d.page_count == 5 and tags(d) == [1, 2, 3] and not d[1].get_text().strip())
d = make(4); T.assemble(d, [{"page": 4}, {"page": 1, "rotate": 90}, {"blank": True}, {"page": 1}])
check("assemble (reorder+rotate+blank+dup)", d.page_count == 4 and [p.rotation for p in d] == [0, 90, 0, 0] and tags(d) == [4, 1, 1])

# ---- sorting
d = make(5, numbers=[3, 1, 5, 2, 4]); T.sort_pages(d, "number")
check("sort by printed page number", tags(d) == [2, 4, 1, 5, 3])
d = make(3, numbers=[2, None, 1]); T.sort_pages(d, "number")
check("sort keeps un-numbered pages after their predecessor", tags(d) == [3, 1, 2])
check("sort by number fails without numbers", raises(T.PdfToolsError, lambda: T.sort_pages(make(3), "number")))
d = make(6); T.sort_pages(d, "duplex")   # scan order 1,3,5,6,4,2 -> labelled a..f
labels = make(6)
for i, n in enumerate([1, 3, 5, 6, 4, 2]):
    labels[i].insert_text((72, 140), f"scan{n}")
T.sort_pages(labels, "duplex")
check("duplex fix (fronts then reversed backs)", [int(p.get_text().split("scan")[1][0]) for p in labels] == [1, 2, 3, 4, 5, 6])
d = make(3); d.insert_pdf(make(1, size=(842, 595)), start_at=0); T.sort_pages(d, "orientation")
check("sort by orientation (portrait first)", d[0].rect.width < d[0].rect.height and d[3].rect.width > d[3].rect.height)

# ---- align
d = make(3); d.insert_pdf(make(1, size=(612, 792))); d.insert_pdf(make(1, size=(842, 595)))
T.normalize(d, "A4")
check("normalize: every page A4 (landscape page stays landscape)", [tuple(round(x) for x in p.rect[2:]) for p in d] == [(595, 842)] * 4 + [(842, 595)])
check("normalize keeps content", tags(d) == [1, 2, 3, 1, 1])
d = make(2); T.normalize(d, "Letter", orient="landscape")
check("normalize to forced landscape", all(tuple(round(x) for x in p.rect[2:]) == (792, 612) for p in d))
d = make(2); T.normalize(d, "first", pages="2")
check("normalize 'first'", d[1].rect.width == d[0].rect.width)

# ---- crop / blanks / metadata / auto-rotate / deskew
d = make(1); T.crop_margins(d, auto=True)
check("auto-crop shrinks the visible area", d[0].cropbox.width < 300 and d[0].cropbox.height < 60)
d = make(3); d.new_page(); d.new_page(); T.remove_blank(d)
check("remove blank pages", d.page_count == 3)
d = make(1); T.set_metadata(d, {"title": "T", "author": "A", "bogus": "x"})
check("metadata", d.metadata["title"] == "T" and d.metadata["author"] == "A")
d = pymupdf.open(); p = d.new_page()
for k in range(5):
    p.insert_text((100 + 30 * k, 700), "sideways text line here", fontsize=12, rotate=90)
T.auto_rotate(d)
check("auto-rotate fixes sideways text", d[0].rotation in (90, 270))
d = make(2); d[0].set_rotation(90); T.auto_rotate(d)
check("auto-rotate compensates a page's own /Rotate", d[0].rotation % 360 == 0 and d[1].rotation == 0)
try:
    from PIL import Image, ImageDraw
    img = Image.new("L", (1240, 1754), 255)
    dr = ImageDraw.Draw(img)
    for y in range(200, 1500, 40):
        dr.rectangle([120, y, 1100, y + 12], fill=0)
    img = img.rotate(3, fillcolor=255)
    buf = io.BytesIO(); img.save(buf, "PNG")
    d = pymupdf.open(); pg = d.new_page(); pg.insert_image(pg.rect, stream=buf.getvalue())
    msg = T.deskew(d)
    check("deskew straightens a tilted scan", "deskewed 1" in msg and d.page_count == 1)
except ImportError:
    print("SKIP deskew (no Pillow)")

# ---- multi-document
a, b = T.save_bytes(make(3)), T.save_bytes(make(2, text="Other"))
m = T.merge([a, (T.save_bytes(make(2)), None), b], page_specs=[None, "2", "1"])
check("merge with per-source page ranges", T.open_pdf(m).page_count == 3 + 1 + 1)
m = T.merge([(locked(), "s3cret"), a])
check("merge a locked source with its password", T.open_pdf(m).page_count == 6 and not T.info(m)["encrypted"])
check("merge a locked source without password fails", raises(T.PasswordRequired, lambda: T.merge([locked(), a])))
parts = T.split(make(7), every=3)
check("split every N", [T.open_pdf(p).page_count for p in parts] == [3, 3, 1])
parts = T.split(make(6), ranges="1-2,5,3-4")
check("split by ranges", [T.open_pdf(p).page_count for p in parts] == [2, 1, 2])
d = make(2); T.append(d, [a, (locked(), "s3cret")])
check("append", d.page_count == 2 + 3 + 3)

# ---- op list (what the API runs)
d = make(8, numbers=[4, 3, 2, 1, 8, 7, 6, 5])
log = T.apply_ops(d, [{"op": "delete", "pages": "8"}, {"op": "sort", "by": "number"}, {"op": "rotate", "pages": "1", "angle": 90}, {"op": "normalize", "size": "A4"}])
check("apply_ops chain", d.page_count == 7 and tags(d) == [4, 3, 2, 1, 7, 6, 5] and d[0].rect.width > d[0].rect.height)  # rotated page -> landscape A4
check("apply_ops summary", len(log) == 4 and "deleted 1" in log[0])
check("unknown op rejected", raises(T.PdfToolsError, lambda: T.apply_ops(make(1), [{"op": "explode"}])))

print(f"\n{check.failed} failed" if check.failed else "\nall passed")
sys.exit(1 if check.failed else 0)
