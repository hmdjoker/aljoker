@echo off
REM Start Aljoker Downloader on Windows. Allow Python through the firewall on "Private networks" when asked.
cd /d "%~dp0"
if exist .venv\Scripts\python.exe (
  .venv\Scripts\python app.py %*
) else (
  python app.py %*
)
pause
