#!/bin/bash
# Restart the dev server on :8765 (uvicorn --reload hangs on Windows, so we restart explicitly).
cd "$(dirname "$0")/.."
for pid in $(netstat -ano | grep ":8765 " | grep LISTEN | awk '{print $5}' | sort -u); do
  powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"ParentProcessId=$pid\" | ForEach-Object { Stop-Process -Id \$_.ProcessId -Force -ErrorAction SilentlyContinue }; Stop-Process -Id $pid -Force -ErrorAction SilentlyContinue"
done
sleep 2
: > logs/server.log
(nohup python -m uvicorn workbench.server:app --port 8765 --log-level debug >> logs/server.log 2>&1 &)
for i in $(seq 1 20); do sleep 1; curl -s -o /dev/null localhost:8765/api/workspaces && { echo "server up on :8765"; exit 0; }; done
echo "server did not come up"; tail -5 logs/server.log; exit 1
