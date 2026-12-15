@echo off
rem Start the local OmniRoute gateway (dashboard http://localhost:20128, API http://localhost:20128/v1).
rem Needs Node 22+. First run: open the dashboard, connect providers, create a combo named omni-cheap.
set OMNIROUTE_SERVER_HOST=127.0.0.1
npx -y omniroute serve
