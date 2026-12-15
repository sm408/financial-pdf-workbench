# Contributing

1. Install: `pip install -r requirements.txt` (extras: `requirements-optional.txt`).
2. Run the server: `bash scripts/restart_server.sh` (debug logging, http://localhost:8765) or `server.bat start` on Windows.
3. Work on a branch; keep changes small and focused.
4. Tests are plain scripts that print `PASS`/`FAIL`. Run the ones covering what you changed
   (see [docs/OPERATIONS.md](docs/OPERATIONS.md#tests)); `tests/unit/` needs no server.
5. Code style: every module and public function/class carries a short docstring; comments explain *why*, not *what*.
6. Never commit local state (`data/`, `logs/`, `exports/`) or secrets (`.omniroute.env`).

## Making a change safely and fast

1. **Know the blast radius.** `python tools/build_graph.py` builds the graphify code graph (AST only, no API key; needs `uv tool install graphifyy`). Then
   `graphify explain "_numeric_layout()"` shows callers and callees, and `graphify query "how are tables built from a pdf page"` answers in the project's own vocabulary.
2. **Run only the tests the change can affect.** `python tools/impact.py --run` maps your changed files through the graph to the tests that depend on them
   (`--api` adds the ones that need the server on :8765). Typical run: seconds, not minutes.
3. **Table engine changes:** find the miss with `python tools/table_audit.py --reparse`, look at it with `python tools/show_table.py <doc> <page> --png out.png`,
   fix it, add a one-page fixture to `tools/make_table_fixtures.py`, record it with `python tests/unit/test_table_golden.py --update <name>`, and review the diff.
4. **Before merging an engine change:** `python tools/regress.py` (short documents, about a minute) shows tables / statements / validation checks before vs after.
