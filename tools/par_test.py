"""Where does the time go when parsing in parallel?  usage: python tools/par_test.py <pdf> [first_page] [count] [workers]"""
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def timed_chunk(args):
    from workbench.parsing import pdf_parser as P
    path, a, b = args
    t0 = time.perf_counter()
    import pymupdf
    doc = pymupdf.open(path)
    t_open = time.perf_counter() - t0
    per = []
    for i in range(a, b):
        t = time.perf_counter()
        P.parse_page(doc[i])
        per.append(round(time.perf_counter() - t, 2))
    return os.getpid(), a, t_open, per, time.perf_counter() - t0


if __name__ == "__main__":
    path = sys.argv[1]
    first = int(sys.argv[2]) if len(sys.argv) > 2 else 20
    count = int(sys.argv[3]) if len(sys.argv) > 3 else 48
    workers = int(sys.argv[4]) if len(sys.argv) > 4 else 4
    pages = list(range(first, first + count))
    t = time.perf_counter()
    r = timed_chunk((path, first, first + count))
    seq = time.perf_counter() - t
    print(f"sequential, 1 process : {seq:5.1f}s total  (open {r[2]:.2f}s, {seq / count:.2f} s/page)  slowest pages: {sorted(r[3], reverse=True)[:5]}")
    for size in (4, 12):
        chunks = [(path, a, min(a + size, first + count)) for a in range(first, first + count, size)]
        with ProcessPoolExecutor(workers) as ex:
            list(ex.map(timed_chunk, [(path, 0, 1)] * workers))  # warm the workers (imports) so we time only the real work
            t = time.perf_counter()
            res = list(ex.map(timed_chunk, chunks))
            wall = time.perf_counter() - t
        busy = sum(x[4] for x in res)
        print(f"{workers} workers, chunk={size:2}: {wall:5.1f}s wall -> {seq / wall:.2f}x | sum of chunk times {busy:.1f}s (vs {seq:.1f}s sequential) | "
              f"doc open per chunk {sum(x[2] for x in res) / len(res):.2f}s")
