@echo off
setlocal
cd /d "%~dp0"
where python.exe >nul 2>nul
if errorlevel 1 (
  py -3 -m tools.arc_migrate
) else (
  python.exe -m tools.arc_migrate
)
if errorlevel 1 pause
