"""Apply a list of page operations to a PDF and summarise the result."""

from .errors import PdfToolsError
from .files import OPS, info, merge, open_pdf, protect, save_bytes, split, unlock


def apply_ops(doc, ops):
    """Apply a list of operations in order; returns a human-readable summary line per op."""
    log = []
    for o in ops:
        fn = OPS.get(o.get("op"))
        if not fn:
            raise PdfToolsError(f"unknown operation '{o.get('op')}'")
        log.append(fn(doc, o))
    return log


# ----------------------------------------------------------------------------- command line
def _cli():
    import argparse
    ap = argparse.ArgumentParser(description="PDF tinkering: merge, split, delete, rotate, sort, align, unlock, protect")
    sub = ap.add_subparsers(dest="cmd", required=True)
    def add(name, *args, **kw):
        p = sub.add_parser(name, help=kw.pop("help", None))
        p.add_argument("-p", "--password", help="password for locked inputs")
        for a, k in args:
            p.add_argument(a, **k)
        return p
    add("info", ("file", {}))
    add("merge", ("files", {"nargs": "+"}), ("-o", {"dest": "out", "required": True}))
    add("split", ("file", {}), ("-o", {"dest": "out", "required": True, "help": "output prefix"}), ("--ranges", {}), ("--every", {"type": int}))
    add("delete", ("file", {}), ("pages", {}), ("-o", {"dest": "out", "required": True}))
    add("rotate", ("file", {}), ("pages", {}), ("angle", {"type": int}), ("-o", {"dest": "out", "required": True}))
    add("sort", ("file", {}), ("by", {"choices": ["number", "size", "orientation", "text", "blank_last", "duplex"]}), ("-o", {"dest": "out", "required": True}))
    add("normalize", ("file", {}), ("--size", {"default": "A4"}), ("-o", {"dest": "out", "required": True}))
    add("unlock", ("file", {}), ("-o", {"dest": "out", "required": True}))
    add("protect", ("file", {}), ("--user-pw", {"required": True}), ("-o", {"dest": "out", "required": True}))
    a = ap.parse_args()
    try:
        if a.cmd == "info":
            print(info(a.file, a.password)); return
        if a.cmd == "merge":
            data = merge([(f, a.password) for f in a.files])
        elif a.cmd == "split":
            for i, b in enumerate(split(open_pdf(a.file, a.password), a.ranges, a.every), 1):
                open(f"{a.out}-{i}.pdf", "wb").write(b)
            return
        elif a.cmd == "unlock":
            data, _ = unlock(a.file, a.password)
        elif a.cmd == "protect":
            data = protect(a.file, a.user_pw, password=a.password)
        else:
            doc = open_pdf(a.file, a.password)
            op = {"delete": {"op": "delete", "pages": getattr(a, "pages", None)}, "rotate": {"op": "rotate", "pages": getattr(a, "pages", None), "angle": getattr(a, "angle", 0)},
                  "sort": {"op": "sort", "by": getattr(a, "by", None)}, "normalize": {"op": "normalize", "size": getattr(a, "size", None)}}[a.cmd]
            print("; ".join(apply_ops(doc, [op])))
            data = save_bytes(doc)
        open(a.out, "wb").write(data)
        print("wrote", a.out)
    except PdfToolsError as e:
        raise SystemExit(f"error: {e}")


if __name__ == "__main__":
    _cli()
