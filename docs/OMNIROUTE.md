# OmniRoute delegation workflow

> Full usage guide: [tasks/README.md](../tasks/README.md)

[OmniRoute](https://github.com/cheaper-inference/OmniRoute) is a local OpenAI-compatible gateway that routes
requests across many providers (subscription -> API key -> cheap -> free) with automatic fallback.
Here it does the menial edits so the expensive model only plans.

## One-time setup

1. `scripts\omniroute.bat` (runs `npx -y omniroute`; Node 22+). Dashboard: http://localhost:20128.
2. In the dashboard connect the providers you want (free tiers are fine) and create a **combo** named
   `omni-cheap` ordered cheapest/free first. Create an API key under *API Manager* (required when the gateway enforces keys).
3. Put the API key in `.omniroute.env` (gitignored, `OMNIROUTE_API_KEY=...`) or set env vars:
   `OMNIROUTE_URL=http://localhost:20128/v1`, `OMNIROUTE_API_KEY=...`, `OMNIROUTE_MODEL=omni-cheap`.

## Day to day

* **Planner (Claude Code, you):** write `tasks/<name>.md` from `tasks/_TEMPLATE.md`, or leave a code comment
  of the form `TODO(omni): <instruction>` after `#` or `//`. Keep each task small and name every file it may touch.
* **Worker:** on a work branch run `python scripts\omni_worker.py` (once) or `--watch` (keeps polling).
  `--list` shows pending tasks without calling the gateway.
* The worker rewrites only the listed files, runs the task's `verify:` command, and rolls back if it fails.
  Result: `done` or `needs-review` (reason stored in the task file's `result:` line). Nothing is committed;
  review with `git diff`.
* Code comments are scanned outside `docs/`, `tasks/` and the worker itself.

## Good vs bad tasks

Good: renames, docstrings, boilerplate, test stubs, type hints, mechanical refactors in one or two files.
Bad: design decisions, parsing/validation logic, anything touching many files or files over 60 KB. Keep those
for the planner.

The worker refuses to run on `main`.
