@echo off
setlocal
pushd "%~dp0..\.." || exit /b 2
set "mode="
choice /C SCRQ /M "WishPCB: [S] Start  [C] Check  [R] Review hooks  [Q] Quit"
set "pick=%errorlevel%"
if "%pick%"=="4" goto quit
if "%pick%"=="1" set "mode=start"
if "%pick%"=="2" set "mode=check"
if "%pick%"=="3" set "mode=review"
if not defined mode goto quit
python -E -s -B -X utf8 "%~dp0wishpcb.py" %mode%
set "rc=%errorlevel%"
pause
popd
exit /b %rc%
:quit
popd
exit /b 0
