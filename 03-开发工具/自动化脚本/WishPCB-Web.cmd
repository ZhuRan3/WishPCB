@echo off
setlocal
if not "%~2"=="" goto usage
set "mode=--profile"
if "%~1"=="" goto ready
if /i "%~1"=="--check" goto ready
if /i not "%~1"=="--offline" goto usage
set "mode=--offline"
:ready
python -E -s -B -X utf8 -c "import sys;sys.exit(sys.version_info < (3,10))" >nul 2>&1
if errorlevel 1 (
    echo WishPCB needs Python 3.10+ on PATH. Tested with Python 3.14.
    echo Install Python, then reopen this launcher.
    if /i not "%~1"=="--check" pause
    exit /b 2
)
if /i "%~1"=="--check" goto check
python -E -s -B -X utf8 "%~dp0workbench.py" %mode% --open
set "rc=%errorlevel%"
if not "%rc%"=="0" (
    echo Check that the entire WishPCB folder was extracted.
    pause
)
exit /b %rc%
:check
python -E -s -B -X utf8 "%~dp0workbench.py" --check
exit /b %errorlevel%
:usage
echo Usage: WishPCB-Web.cmd [--offline ^| --check]
exit /b 2
