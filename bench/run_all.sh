#!/bin/bash
# Runs every engine on the same PDF, one process each, sequentially. usage: run_all.sh <pdf> <outdir>
PDF="$1"; OUT="${2:-logs/bench}"; mkdir -p "$OUT"
for e in rules docling-fast docling tatr-fin tatr-all; do
  echo "== $e $(date +%T)"; PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe bench/run_engine.py $e "$PDF" "$OUT/$e.json" 2>&1 | grep -vE "Warning|warn|Loading weights|^\s*$" | tail -4
done
echo "== ALL DONE $(date +%T)"
