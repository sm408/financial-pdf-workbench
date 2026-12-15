status: todo
files: workbench/example.py, tests/test_example.py
verify: python -m pytest tests/test_example.py -q
---
Plain-language instruction for the cheap model: what to change, in which function,
and what must stay untouched. Copy this file to tasks/<short-name>.md.
Status becomes done or needs-review after the worker runs.
