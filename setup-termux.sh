#!/data/data/com.termux/files/usr/bin/bash
# One-time setup for running the downloader directly on an Android phone (Termux).
set -e
cd "$(dirname "$0")"

echo "==> Installing Python, ffmpeg and Node.js…"
pkg update -y
pkg install -y python ffmpeg nodejs

echo "==> Installing Python packages…"
pip install --upgrade -r requirements.txt

chmod +x start.sh
echo
echo "All set! Start the server with:   ./start.sh"
echo "Then open  http://127.0.0.1:5000  in Chrome on this phone."
