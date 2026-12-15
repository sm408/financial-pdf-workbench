"""Microsoft Table Transformer pipeline: detect tables -> recognise structure -> fill cells from PDF words."""
import time

DET = "microsoft/table-transformer-detection"
STRUCT = "microsoft/table-transformer-structure-recognition-v1.1-fin"
ZOOM = 2.0


def _suppress(boxes, axis):
    """Drop duplicate rows (axis=1, y) / columns (axis=0, x): keep the higher score when ranges overlap >60%."""
    keep = []
    for b in sorted(boxes, key=lambda b: -b["score"]):
        lo, hi = b["box"][axis], b["box"][axis + 2]
        dup = False
        for k in keep:
            klo, khi = k["box"][axis], k["box"][axis + 2]
            ov = min(hi, khi) - max(lo, klo)
            if ov > 0.6 * min(hi - lo, khi - klo):
                dup = True
                break
        if not dup:
            keep.append(b)
    return sorted(keep, key=lambda b: b["box"][axis])


def _model(name):
    """transformers 5.x validates configs strictly; these 2022 checkpoints store `dilation: null`."""
    import json
    from huggingface_hub import hf_hub_download
    from transformers import TableTransformerConfig, TableTransformerForObjectDetection
    cfg = json.load(open(hf_hub_download(name, "config.json"), encoding="utf-8"))
    cfg = {k: v for k, v in cfg.items() if v is not None or k not in ("dilation",)}
    cfg.setdefault("dilation", False)
    return TableTransformerForObjectDetection.from_pretrained(name, config=TableTransformerConfig.from_dict(cfg)).eval()


def load(struct=STRUCT):
    import torch
    from transformers import AutoImageProcessor
    torch.set_grad_enabled(False)
    return {"det_p": AutoImageProcessor.from_pretrained(DET), "str_p": AutoImageProcessor.from_pretrained(struct),
            "det": _model(DET), "str": _model(struct)}


def _detect(model, proc, img, thr, edge):
    import torch
    inp = proc(images=img, return_tensors="pt", size={"shortest_edge": edge, "longest_edge": edge})
    out = model(**inp)
    res = proc.post_process_object_detection(out, threshold=thr, target_sizes=[(img.height, img.width)])[0]
    labels = model.config.id2label
    return [{"label": labels[int(l)], "score": float(s), "box": [float(v) for v in b]}
            for s, l, b in zip(res["scores"], res["labels"], res["boxes"])]


def parse_page(models, page):
    import pymupdf
    from PIL import Image
    pix = page.get_pixmap(matrix=pymupdf.Matrix(ZOOM, ZOOM))
    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    words = page.get_text("words")
    tables = []
    for t in _detect(models["det"], models["det_p"], img, 0.7, 800):
        if t["label"] != "table":
            continue
        pad = 24
        x0, y0 = max(0, t["box"][0] - pad), max(0, t["box"][1] - pad)
        x1, y1 = min(img.width, t["box"][2] + pad), min(img.height, t["box"][3] + pad)
        crop = img.crop((int(x0), int(y0), int(x1), int(y1)))
        objs = _detect(models["str"], models["str_p"], crop, 0.5, 1000)

        def to_pdf(b):
            return [(b[0] + x0) / ZOOM, (b[1] + y0) / ZOOM, (b[2] + x0) / ZOOM, (b[3] + y0) / ZOOM]
        for o in objs:
            o["box"] = to_pdf(o["box"])
        rows = _suppress([o for o in objs if o["label"] == "table row"], 1)
        cols = _suppress([o for o in objs if o["label"] == "table column"], 0)
        heads = [o for o in objs if o["label"] == "table column header"]
        spans = [o for o in objs if o["label"] == "table spanning cell" and o["score"] > 0.6]
        if not rows or not cols:
            continue
        grid = [[None] * len(cols) for _ in rows]  # text per cell
        owner = {}                                  # (r,c) -> top-left (r,c) of its spanning group
        for sp in spans:
            cells = [(r, c) for r, ro in enumerate(rows) for c, co in enumerate(cols)
                     if sp["box"][0] <= (co["box"][0] + co["box"][2]) / 2 <= sp["box"][2]
                     and sp["box"][1] <= (ro["box"][1] + ro["box"][3]) / 2 <= sp["box"][3]]
            if len(cells) > 1:
                for rc in cells:
                    owner.setdefault(rc, cells[0])
        for w in words:
            cx, cy = (w[0] + w[2]) / 2, (w[1] + w[3]) / 2
            r = next((i for i, ro in enumerate(rows) if ro["box"][1] <= cy <= ro["box"][3]), None)
            c = next((j for j, co in enumerate(cols) if co["box"][0] <= cx <= co["box"][2]), None)
            if r is None or c is None:
                continue
            r, c = owner.get((r, c), (r, c))
            grid[r][c] = ((grid[r][c] or "") + " " + w[4]).strip()
        head_rows = {r for r, ro in enumerate(rows) for h in heads
                     if h["box"][1] <= (ro["box"][1] + ro["box"][3]) / 2 <= h["box"][3]}
        hdr = [""] * len(cols)
        for r in sorted(head_rows):
            for c in range(len(cols)):
                txt = grid[owner.get((r, c), (r, c))[0]][owner.get((r, c), (r, c))[1]]  # spanning text is shared
                if txt:
                    hdr[c] = (hdr[c] + " " + txt).strip()
        body = [[g or "" for g in grid[r]] for r in range(len(rows)) if r not in head_rows]
        tables.append({"page": page.number + 1, "rows": ([hdr] if head_rows else []) + body,
                       "bbox": to_pdf([t["box"][0], t["box"][1], t["box"][2], t["box"][3]]),
                       "has_header": bool(head_rows)})
    return tables
