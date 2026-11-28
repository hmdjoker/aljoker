#!/usr/bin/env sh
# Start Aljoker Downloader (Linux, macOS, Android/Termux).
# Extra options are passed through, e.g.:  ./start.sh --port 8080
cd "$(dirname "$0")" || exit 1

# On Android, stop the phone from putting Termux to sleep while downloading.
command -v termux-wake-lock >/dev/null 2>&1 && termux-wake-lock

PY=$(command -v python3 || command -v python)
[ -x .venv/bin/python ] && PY=.venv/bin/python
exec "$PY" app.py "$@"
