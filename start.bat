@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Creating Python virtual environment...
    python -m venv .venv
    .venv\Scripts\pip.exe install -r requirements.txt
)
echo Starting Censor Studio on http://127.0.0.1:8765 ...
start "" http://127.0.0.1:8765
.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8765
pause

