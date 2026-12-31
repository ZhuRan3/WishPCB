@echo off
setlocal
python -E -s -B -X utf8 "%~dp0workbench.py" --profile --open
if errorlevel 1 pause
