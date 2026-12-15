"""Delegate menial tasks to cheap models through a local OmniRoute gateway.

Tasks come from two places:
  * tasks/*.md                  one file per task (see tasks/_TEMPLATE.md)
  * "# TODO(omni): <what>"      comments in code (also "//"), one task per comment

For each task the worker asks the model for full replacements of the listed
files, writes them, runs the task's verify command and rolls back on failure.
Nothing is committed; review with `git diff`.

  python scripts/omni_worker.py            # run every todo task once
  python scripts/omni_worker.py --watch    # keep polling for new tasks
  python scripts/omni_worker.py --list     # show what would run
Env: OMNIROUTE_URL (http://localhost:20128/v1), OMNIROUTE_API_KEY, OMNIROUTE_MODEL (default omni-cheap).
"""
import argparse, json, os, re, subprocess, sys, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TASKS = ROOT / "tasks"
ENV_FILE = ROOT / ".omniroute.env"  # gitignored; KEY=value lines (OMNIROUTE_API_KEY, ...)
if ENV_FILE.is_file():
    for _l in ENV_FILE.read_text(encoding="utf-8").splitlines():
        if "=" in _l and not _l.lstrip().startswith("#"):
            os.environ.setdefault(*[s.strip() for s in _l.split("=", 1)])
URL = os.environ.get("OMNIROUTE_URL", "http://localhost:20128/v1").rstrip("/")
KEY = os.environ.get("OMNIROUTE_API_KEY", "")
MODEL = os.environ.get("OMNIROUTE_MODEL", "omni-cheap")
MAX_FILE = 60_000  # bytes; bigger files are not menial, send them back for review
TODO_RE = re.compile(r"(?:#|//)\s*TODO\(omni\):\s*(.+)")
SKIP_DIRS = {".git", ".venv", "node_modules", "data", "logs", "exports", "__pycache__", "tasks", "docs"}
SELF = Path(__file__).resolve()
SYSTEM = (
    "You make small, exact code edits. You get an instruction and the full text of some files. "
    "Reply with ONLY the changed files, each as:\n=== FILE: <path> ===\n<entire new file content>\n=== END ===\n"
    "Change nothing beyond the instruction. Keep style, comments and line endings. No commentary."
)


def ask(instruction, files):
    body = "\n\n".join(f"--- {p} ---\n{t}" for p, t in files.items())
    payload = {"model": MODEL, "temperature": 0,
               "messages": [{"role": "system", "content": SYSTEM},
                            {"role": "user", "content": f"Instruction:\n{instruction}\n\nFiles:\n{body}"}]}
    req = urllib.request.Request(f"{URL}/chat/completions", json.dumps(payload).encode(),
                                 {"Content-Type": "application/json", **({"Authorization": f"Bearer {KEY}"} if KEY else {})})
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.load(r)["choices"][0]["message"]["content"]


def parse_reply(text):
    return {m.group(1).strip(): m.group(2) for m in re.finditer(r"=== FILE: (.+?) ===\n(.*?)\n=== END ===", text, re.S)}


def read_task(path):
    head, _, body = path.read_text(encoding="utf-8").partition("\n---\n")
    meta = dict(l.split(":", 1) for l in head.splitlines() if ":" in l)
    meta = {k.strip(): v.strip() for k, v in meta.items()}
    files = [f.strip() for f in meta.get("files", "").split(",") if f.strip()]
    return {"id": path.stem, "path": path, "status": meta.get("status", "todo"), "files": files,
            "verify": meta.get("verify", ""), "text": body.strip()}


def set_status(task, status, note=""):
    p = task["path"]
    txt = p.read_text(encoding="utf-8")
    txt = re.sub(r"^status:.*$", f"status: {status}", txt, count=1, flags=re.M)
    txt = re.sub(r"^result:.*\n", "", txt, flags=re.M)
    if note:
        txt = txt.replace("\n---\n", f"\nresult: {note[:300]!r}\n---\n", 1)
    p.write_text(txt, encoding="utf-8")


def todo_comment_tasks():
    out = []
    for p in ROOT.rglob("*"):
        if not p.is_file() or p.resolve() == SELF or SKIP_DIRS & set(p.relative_to(ROOT).parts) \
                or p.suffix in {".pdf", ".png", ".jpg", ".db", ".xlsx"}:
            continue
        try:
            lines = p.read_text(encoding="utf-8").splitlines()
        except (UnicodeDecodeError, OSError):
            continue
        for i, l in enumerate(lines, 1):
            m = TODO_RE.search(l)
            if m:
                rel = p.relative_to(ROOT).as_posix()
                out.append({"id": f"{rel}:{i}", "path": None, "status": "todo", "files": [rel], "verify": "",
                            "text": f"Do this and delete the TODO(omni) comment: {m.group(1)} (comment is on line {i})"})
    return out


def run(task):
    """Return (ok, note). Files are restored on any failure."""
    originals = {}
    for f in task["files"]:
        p = ROOT / f
        if not p.is_file() or p.stat().st_size > MAX_FILE:
            return False, f"{f} missing or over {MAX_FILE} bytes: not a menial task"
        originals[f] = p.read_text(encoding="utf-8")
    try:
        edits = parse_reply(ask(task["text"], originals))
    except Exception as e:  # gateway down, timeout, bad JSON
        return False, f"gateway error: {e}"
    if not edits or set(edits) - set(originals):
        return False, f"reply empty or touched files outside scope: {sorted(set(edits) - set(originals))}"
    for f, t in edits.items():
        if originals[f].endswith("\n") and not t.endswith("\n"):
            t += "\n"  # models tend to drop the final newline
        (ROOT / f).write_text(t, encoding="utf-8")
    if task["verify"]:
        r = subprocess.run(task["verify"], shell=True, cwd=ROOT, capture_output=True, text=True)
        if r.returncode:
            for f, t in originals.items():
                (ROOT / f).write_text(t, encoding="utf-8")
            return False, "verify failed, rolled back: " + (r.stdout + r.stderr).strip()[-200:]
    return True, f"edited {', '.join(sorted(edits))}"


def current_branch():
    return subprocess.run(["git", "branch", "--show-current"], cwd=ROOT, capture_output=True, text=True).stdout.strip()


def pending():
    tasks = [read_task(p) for p in sorted(TASKS.glob("*.md")) if not p.name.startswith(("_", "README"))]
    return [t for t in tasks + todo_comment_tasks() if t["status"] == "todo"]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--watch", action="store_true")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--interval", type=int, default=20)
    a = ap.parse_args()
    if a.list:
        for t in pending():
            print(t["id"], t["files"], t["text"][:80])
        return
    if current_branch() in ("main", "master", ""):
        sys.exit("refusing to edit on main: switch to a work branch first (git switch -c omni/work)")
    while True:
        for t in pending():
            ok, note = run(t)
            print(("done   " if ok else "REVIEW "), t["id"], "-", note)
            if t["path"]:
                set_status(t, "done" if ok else "needs-review", note)
        if not a.watch:
            return
        time.sleep(a.interval)


if __name__ == "__main__":
    main()
