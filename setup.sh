#!/usr/bin/env sh
# One-time setup on a computer (Linux / macOS). Creates a private Python environment in .venv
set -e
cd "$(dirname "$0")"
PY=$(command -v python3 || command -v python)
"$PY" -m venv .venv
.venv/bin/pip install --upgrade pip >/dev/null
.venv/bin/pip install --upgrade -r requirements.txt
chmod +x start.sh

command -v ffmpeg >/dev/null 2>&1 || echo "NOTE: ffmpeg not found. Install it for HD video and MP3 (macOS: brew install ffmpeg, Ubuntu/Debian: sudo apt install ffmpeg)."
command -v node >/dev/null 2>&1 || command -v deno >/dev/null 2>&1 || echo "NOTE: Node.js or Deno not found. Install one so YouTube offers all formats (https://nodejs.org)."
echo
echo "Done! Start the server with:   ./start.sh"
