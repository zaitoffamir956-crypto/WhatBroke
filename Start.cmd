@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1
set "CHECK="
if /i "%~1"=="--check" set "CHECK=--check"
set "PYLAUNCHER_ALLOW_INSTALL="
set "PYTHON_MANAGER_AUTOMATIC_INSTALL=false"
set "EXE="
set "FLAGS="
if exist "%~dp0runtime\python.exe" (
    set "EXE=%~dp0runtime\python.exe"
    goto launch
)
if defined WHATBROKE_PYTHON call :probe "%WHATBROKE_PYTHON%"
if defined EXE goto launch
for %%P in (py.exe) do if not "%%~$PATH:P"=="" call :probe "%%~$PATH:P" -3
if defined EXE goto launch
for /d %%P in ("%LocalAppData%\Programs\Python\Python3*" "%ProgramFiles%\Python3*") do (
    if not defined EXE if exist "%%~fP\python.exe" call :probe "%%~fP\python.exe"
)
if defined EXE goto launch
set "CACHED=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if exist "%CACHED%" call :probe "%CACHED%"
if defined EXE goto launch
for %%P in (python.exe python3.exe) do if not defined EXE if not "%%~$PATH:P"=="" call :probe "%%~$PATH:P"
if defined EXE goto launch
echo WhatBroke needs Python 3.11+ with Tk 8.6.
echo Use the Windows portable ZIP or set WHATBROKE_PYTHON to a working python.exe.
set "RC=1"
goto failed

:probe
if not exist "%~1" exit /b 1
"%~1" %2 -I -B -S -c "import sys,tkinter; sys.exit(0 if sys.version_info >= (3,11) and tkinter.TkVersion >= 8.6 else 1)" >nul 2>&1
if not "%errorlevel%"=="0" exit /b 1
set "EXE=%~1"
set "FLAGS=%2"
exit /b 0

:launch
"%EXE%" %FLAGS% -E -B -S -m whatbroke %CHECK%
set "RC=%errorlevel%"
if "%RC%"=="0" exit /b 0
echo WhatBroke failed with exit code %RC%.
:failed
if not defined CHECK pause
exit /b %RC%
