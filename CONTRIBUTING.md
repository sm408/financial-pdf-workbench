# Contributing

1. Install: `pip install -r requirements.txt` (extras: `requirements-optional.txt`).
2. Run the server: `bash scripts/restart_server.sh` (debug logging, http://localhost:8765) or `server.bat start` on Windows.
3. Work on a branch; keep changes small and focused.
4. Tests are plain scripts that print `PASS`/`FAIL`. Run the ones covering what you changed
   (see [docs/OPERATIONS.md](docs/OPERATIONS.md#tests)); `tests/unit/` needs no server.
5. Code style: every module and public function/class carries a short docstring; comments explain *why*, not *what*.
6. Never commit local state (`data/`, `logs/`, `exports/`) or secrets (`.omniroute.env`).
