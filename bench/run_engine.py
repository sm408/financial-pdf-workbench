"""Run ONE engine on a PDF in this process and record time + resource usage.

usage: run_engine.py <rules|docling|docling-fast|tatr-fin|tatr-all> <pdf> <out.json>
Each engine runs in its own process so peak memory is not polluted by the others.
"""
import json
import os
import re
import sys
import threading
import time

import psutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "bench"))
from common import finalize  # noqa: E402

engine, pdf, out = sys.argv[1:4]
proc = psutil.Process()
peak = [0]
stop = threading.Event()


def sampler():
    while not stop.is_set():
        try:
            peak[0] = max(peak[0], proc.memory_info().rss + sum(c.memory_info().rss for c in proc.children(recursive=True)))
        except Exception:
            pass
        time.sleep(0.05)


threading.Thread(target=sampler, daemon=True).start()
t0 = time.perf_counter()
cpu0 = sum(proc.cpu_times()[:2])
T = {}
tables = []
page_times = []


def mark(name, since):
    T[name] = round(time.perf_counter() - since, 2)


if engine == "rules":
    t = time.perf_counter()
    from workbench.parsing.pdf_parser import parse_pdf
    mark("import_s", t)
    t = time.perf_counter()
    last = [t]

    def on_page(i, n):
        now = time.perf_counter()
        page_times.append(round(now - last[0], 2))
        last[0] = now
    res = parse_pdf(pdf, on_page=on_page)
    mark("run_s", t)
    T["load_s"] = 0
    for p in res["pages"]:
        for b in p["blocks"]:
            if b["type"] == "table":
                tables.append({"page": p["page"], "rows": b["rows"], "bbox": b["bbox"]})

elif engine.startswith("docling"):
    t = time.perf_counter()
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions, TableFormerMode
    from docling.document_converter import DocumentConverter, PdfFormatOption
    mark("import_s", t)
    opts = PdfPipelineOptions()
    opts.do_ocr = False  # the PDF has a text layer; OCR would only add time
    opts.table_structure_options.mode = TableFormerMode.FAST if engine == "docling-fast" else TableFormerMode.ACCURATE
    conv = DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)})
    t = time.perf_counter()
    conv.initialize_pipeline(InputFormat.PDF)
    mark("load_s", t)
    t = time.perf_counter()
    doc = conv.convert(pdf).document
    mark("run_s", t)
    for tb in doc.tables:
        d = tb.data
        ncols = d.num_cols
        hdr = [[] for _ in range(ncols)]
        body = {}
        for c in d.table_cells:
            if c.column_header:  # a header cell spanning several columns is shared by all of them
                for col in range(c.start_col_offset_idx, c.end_col_offset_idx):
                    hdr[col].append((c.start_row_offset_idx, c.text))
            else:
                body.setdefault(c.start_row_offset_idx, {})[c.start_col_offset_idx] = c.text
        header = [" ".join(t for _, t in sorted(set(h))) for h in hdr]
        rows = ([header] if any(header) else []) + [[body[r].get(j, "") for j in range(ncols)] for r in sorted(body)]
        tables.append({"page": tb.prov[0].page_no if tb.prov else None, "rows": rows, "has_header": any(header)})

elif engine.startswith("tatr"):
    t = time.perf_counter()
    import pymupdf
    import tatr
    mark("import_s", t)
    t = time.perf_counter()
    models = tatr.load(tatr.STRUCT.replace("v1.1-fin", "v1.1-all") if engine == "tatr-all" else tatr.STRUCT)
    mark("load_s", t)
    t = time.perf_counter()
    doc = pymupdf.open(pdf)
    for page in doc:
        tp = time.perf_counter()
        tables += tatr.parse_page(models, page)
        page_times.append(round(time.perf_counter() - tp, 2))
    mark("run_s", t)
else:
    sys.exit("unknown engine " + engine)

stop.set()
wall = time.perf_counter() - t0
cpu = sum(proc.cpu_times()[:2]) - cpu0
for tb in tables:
    tb["rows"] = finalize(tb["rows"])
tables = [tb for tb in tables if len(tb["rows"]) >= 2]
json.dump({"engine": engine, "pdf": os.path.basename(pdf), "tables": tables,
           "metrics": {"wall_s": round(wall, 1), "cpu_s": round(cpu, 1), "cpu_util": round(cpu / wall, 2),
                       "peak_rss_mb": round(peak[0] / 1e6), "page_s": page_times, **T,
                       "cores": psutil.cpu_count()}}, open(out, "w", encoding="utf-8"), indent=1)
print(engine, "done", json.dumps({"wall_s": round(wall, 1), "peak_rss_mb": round(peak[0] / 1e6)}))
