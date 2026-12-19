@echo off
setlocal
cd /d "%~dp0"
set "PYTHONDONTWRITEBYTECODE=1"
if defined WHATBROKE_PYTHON (
  "%WHATBROKE_PYTHON%" -m whatbroke
) else (
  where py.exe >nul 2>&1
  if errorlevel 1 (python -m whatbroke) else (py -3 -m whatbroke)
)
if errorlevel 1 pause
