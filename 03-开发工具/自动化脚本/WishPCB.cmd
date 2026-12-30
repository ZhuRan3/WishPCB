@echo off
setlocal
pushd "%~dp0..\.." || exit /b 2
choice /C SCRQ /M "WishPCB: [S] Start  [C] Check  [R] Review hooks  [Q] Quit"
if errorlevel 4 goto quit
set "mode=start"
if errorlevel 2 set "mode=check"
if errorlevel 3 set "mode=review"
python -E -s -B -X utf8 "%~dp0wishpcb.py" %mode%
pause
:quit
popd
endlocal
