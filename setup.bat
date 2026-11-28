@echo off
REM One-time setup on Windows. Requires Python 3.10+ from python.org (tick "Add python.exe to PATH").
cd /d "%~dp0"
python -m venv .venv || goto :error
.venv\Scripts\python -m pip install --upgrade -r requirements.txt || goto :error
where ffmpeg >nul 2>nul || (
  echo ffmpeg not found - installing a bundled copy for HD video and MP3...
  .venv\Scripts\python -m pip install imageio-ffmpeg
)
where node >nul 2>nul || echo NOTE: Install Node.js from https://nodejs.org so YouTube offers all formats.
echo.
echo Done! Double-click start.bat to run the server.
pause
exit /b 0
:error
echo Setup failed. Make sure Python 3.10+ is installed and on PATH.
pause
exit /b 1
