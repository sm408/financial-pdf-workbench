"""Which tests does this change affect?  python tools/impact.py [--base REF] [--run] [--api] [files ...]

Uses the graphify code graph (graphify-out/graph.json, built by tools/build_graph.py) to find every file that depends on the
changed files (imports, calls, re-exports, inheritance) and picks the tests among them.  Changed files default to
`git status` plus `git diff REF` (REF defaults to HEAD).  --run executes only those tests; --api also runs tests that need the
server on :8765 (skipped, with a note, if it is not up).  The graph is rebuilt first when it is older than the sources.
"""
import argparse
import collections
import json
import os
import subprocess
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GRAPH = os.path.join(ROOT, "graphify-out", "graph.json")
DEP = {"imports", "imports_from", "calls", "indirect_call", "re_exports", "inherits", "references", "method"}


def changed_files(base):
    out = set()
    for cmd in (["git", "status", "--porcelain"], ["git", "diff", "--name-only", base]):
        res = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True).stdout.splitlines()
        out |= {(line[3:] if cmd[1] == "status" else line).strip().strip('"').split(" -> ")[-1] for line in res}
    return {f.replace("\\", "/") for f in out if f}


def graphify_python():
    """The interpreter that has graphify installed (recorded by the /graphify skill, else uv's tool environment, else this one)."""
    rec = os.path.join(ROOT, "graphify-out", ".graphify_python")
    if os.path.exists(rec):
        return open(rec, encoding="utf-8").read().strip()
    try:
        r = subprocess.run(["uv", "tool", "run", "--from", "graphifyy", "python", "-c", "import sys; print(sys.executable)"], capture_output=True, text=True)
        return r.stdout.strip() or sys.executable
    except OSError:
        return sys.executable


def stale():
    if not os.path.exists(GRAPH):
        return True
    t = os.path.getmtime(GRAPH)
    return any(os.path.getmtime(os.path.join(d, f)) > t for top in ("workbench", "tests", "tools") for d, _, fs in os.walk(os.path.join(ROOT, top)) for f in fs if f.endswith(".py"))


def load():
    g = json.load(open(GRAPH, encoding="utf-8"))
    file_of = {n["id"]: n.get("source_file", "").replace("\\", "/") for n in g["nodes"]}
    rdeps = collections.defaultdict(set)
    for e in g["links"]:
        if e.get("relation") in DEP:
            a, b = file_of.get(e["source"]), file_of.get(e["target"])
            if a and b and a != b:
                rdeps[b].add(a)           # a depends on b
    return rdeps


def affected(changed, rdeps):
    seen, todo = set(changed), list(changed)
    while todo:
        for d in rdeps.get(todo.pop(), ()):
            if d not in seen:
                seen.add(d)
                todo.append(d)
    return seen


def needs_server(path):
    return "/api/" in path or "/ui/" in path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*")
    ap.add_argument("--base", default="HEAD")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--api", action="store_true")
    a = ap.parse_args()
    if stale():
        print("graph missing or stale: rebuilding ...")
        subprocess.run([graphify_python(), os.path.join(ROOT, "tools", "build_graph.py")], cwd=ROOT, check=False)
    changed = {f for f in (a.files or changed_files(a.base)) if f.endswith(".py")}
    hit = affected(changed, load())
    tests = sorted(f for f in hit if f.startswith("tests/") and os.path.basename(f).startswith(("test_", "ui_")))
    print(f"changed: {len(changed)} python file(s); depending files: {len(hit) - len(changed)}")
    print("affected tests:", *(f"  {t}{'  [needs server]' if needs_server(t) else ''}" for t in tests), sep="\n") if tests else print("affected tests: none")
    if not a.run:
        return 0
    up = False
    try:
        up = urllib.request.urlopen("http://localhost:8765/api/workspaces", timeout=2).status == 200
    except Exception:
        pass
    fail, t00 = 0, time.time()
    for t in tests:
        if needs_server(t) and not (a.api and up):
            print(f"SKIP {t} ({'server not running' if a.api else 'pass --api to include'})")
            continue
        t0 = time.time()
        r = subprocess.run([sys.executable, t], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
        ok = r.returncode == 0
        fail += not ok
        print(f"{'PASS' if ok else 'FAIL'} {t}  ({time.time() - t0:.1f}s)")
        if not ok:
            print("\n".join(l for l in (r.stdout + r.stderr).splitlines() if l.startswith(("FAIL", "Traceback", "  File", "AssertionError")) or "Error" in l)[:1500])
    print(f"\n{fail} failed in {time.time() - t00:.1f}s" if fail else f"\nall passed in {time.time() - t00:.1f}s")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
