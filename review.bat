@echo off
cd /d "%~dp0"
if not exist "D\runs\phase3\verified\evidence_review_final.json" (
 echo Extract phase3_local.zip into D\runs first.
 pause
 exit /b 1
)
set "PY=python"
if exist "B\.venv\Scripts\python.exe" set "PY=B\.venv\Scripts\python.exe"
"%PY%" -B -X utf8 C\review\groups.py
if errorlevel 1 pause
