@echo off
cd /d "%~dp0"
echo ============================================================
echo   Censor Studio - Installing Offline CPU AI (faster-whisper)
echo ============================================================
echo.
if not exist ".venv\Scripts\python.exe" (
    echo Creating Python virtual environment first...
    python -m venv .venv
    .venv\Scripts\pip.exe install -r requirements.txt
)
echo Installing faster-whisper (no NVIDIA GPU required)...
.venv\Scripts\pip.exe install -r requirements-ai.txt
echo.
echo Done! You can now close this window and run start.bat.
pause

