# OmniRoute task delegation

Plan with the expensive model, let cheap models do the menial edits. The planner writes small tasks here;
`scripts/omni_worker.py` sends them to a local [OmniRoute](https://github.com/cheaper-inference/OmniRoute)
gateway, which routes to cheap or free models with automatic fallback.

```
planner (Claude Code / you)  ->  tasks/*.md + TODO(omni) comments
                                        |
                       scripts/omni_worker.py  (edit, verify, roll back on failure)
                                        |
                       OmniRoute  http://localhost:20128/v1  ->  combo "omni-cheap"
```

## Setup (once)

1. Start the gateway: `scripts\omniroute.bat` (needs Node 22+; leave the window open).
   Dashboard: http://localhost:20128
2. Connect providers (free tiers are fine): `/dashboard/free-tiers` lists them, then add the connections on the Providers page.
3. Create a combo named **`omni-cheap`** at `/dashboard/combos`, cheapest or free models first.
4. Create an API key at `/dashboard/api-manager` and save it in `.omniroute.env` at the repo root
   (gitignored, never commit it):

   ```
   OMNIROUTE_API_KEY=sk-...
   ```

Optional settings (env vars or the same file): `OMNIROUTE_URL` (default `http://localhost:20128/v1`),
`OMNIROUTE_MODEL` (default `omni-cheap`).

## Writing a task

**A task file.** Copy `_TEMPLATE.md` to `tasks/<short-name>.md`:

```
status: todo
files: workbench/foo.py, tests/test_foo.py
verify: python -m pytest tests/test_foo.py -q
---
Add type hints to every function in foo.py. Do not change behaviour or names.
```

* `files:` is the only set of files the model may change (comma separated). A reply touching anything else is rejected.
* `verify:` is run after the edit. If it exits non-zero the files are restored. Leave empty to skip (not recommended).
* The text after `---` is the instruction. Be specific about what must stay untouched.

**A code comment.** Leave `# TODO(omni): <instruction>` (or `//` in other languages) in any file. The worker edits
that file and deletes the comment. There is no `verify`, so keep these trivial. Comments under `docs/`, `tasks/` and
the worker itself are ignored.

## Running

Always on a work branch (the worker refuses `main`):

```
git switch -c omni/work
python scripts\omni_worker.py            # run every todo task once
python scripts\omni_worker.py --watch    # keep polling (every 20s, --interval N to change)
python scripts\omni_worker.py --list     # show pending tasks, no gateway calls
```

Output per task: `done` or `REVIEW` with the reason. The task file's `status:` becomes `done` or `needs-review`,
with a `result:` line. Nothing is committed: review with `git diff`, keep what you like, `git checkout -- <file>` the rest.
To retry a `needs-review` task, edit the instruction if needed and set `status: todo` again.

## What to delegate

Good: renames, docstrings, type hints, boilerplate, test stubs, mechanical refactors in one or two files.
Not good: design decisions, parsing or validation logic, many-file changes, files over 60 KB (rejected as
`needs-review`). Keep those for the planner.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `gateway error: ... Connection refused` | Gateway not running: start `scripts\omniroute.bat`. |
| `HTTP Error 401` | Missing or wrong `OMNIROUTE_API_KEY` in `.omniroute.env`. |
| `Upstream response failed quality validation` | Every model in the combo failed or returned junk. Retry, or add a stronger model to `omni-cheap`. |
| `reply empty or touched files outside scope` | The model ignored the format or edited other files. Tighten the instruction or retry. |
| `verify failed, rolled back` | The edit broke the check; files are restored. Make the instruction more precise. |
| Port already in use on 20128 | Another OmniRoute is running. Stop it (`netstat -ano | findstr 20128`, then `taskkill /F /PID <pid>`). |
| Gateway reachable from your network | It listens on all interfaces. Keep API-key enforcement on. |
