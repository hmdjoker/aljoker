# Aljoker Downloader

A small website you run on your own device to download YouTube videos and audio in the format you want. It works in your phone's browser.

- **Video:** MP4 (H.264, plays everywhere), WebM, MKV. Every quality the video has: 144p up to 4K/8K, 60fps and HDR.
- **Audio:** MP3 at 96–320 kbps, plus M4A and OPUS in the original quality, and WAV and FLAC. MP3 and M4A files include the cover art and tags.
- Shows the size of each option before you download, with a live progress bar, speed and time left.
- Run several downloads at once and cancel any of them.
- When a file is ready it saves to your phone's **Downloads** folder by itself.
- Light and dark themes. You can add it to your home screen like an app.
- On Android, share a link from the YouTube app straight to the downloader (see below).

It's built on [yt-dlp](https://github.com/yt-dlp/yt-dlp) and Flask.

---

## Option A: run it on your Android phone (no computer needed)

1. Install **Termux** from [F-Droid](https://f-droid.org/packages/com.termux/). The Play Store version is outdated.
2. Open Termux and run:

   ```sh
   pkg install -y git
   git clone https://github.com/hmdjoker/aljoker
   cd aljoker
   bash setup-termux.sh
   ```

3. Start the server:

   ```sh
   ./start.sh
   ```

4. Open **Chrome** and go to **http://127.0.0.1:5000**

To start it again later, open Termux and run `cd aljoker && ./start.sh`.

**Share from the YouTube app:** in Chrome, open the ⋮ menu and choose **Add to Home screen** (or **Install app**). After that, "Aljoker" appears in the YouTube app's **Share** menu. Pick it and the video opens in the downloader.

## Option B: run it on a computer and use it from your phone (Android or iPhone)

Your phone and computer must be on the **same Wi-Fi**.

You need:
- [Python 3.10+](https://www.python.org/downloads/)
- [ffmpeg](https://ffmpeg.org/download.html), for HD video and MP3
- [Node.js](https://nodejs.org) or [Deno](https://deno.com), so YouTube offers every format

| | Setup (once) | Start |
|---|---|---|
| **Windows** | Double-click `setup.bat` | Double-click `start.bat` |
| **macOS / Linux** | `sh setup.sh` | `./start.sh` |

On Windows, `setup.bat` installs a bundled copy of ffmpeg for you if you don't have one.

When the server starts, it prints an address such as `http://192.168.1.20:5000` and a **QR code**. Open `http://127.0.0.1:5000` on the computer and the page shows the same QR code. Scan it with your phone camera, or type the address into the phone's browser.

> **Windows: if the page opens on the computer but not on the phone,** the Windows Firewall is blocking it. Double-click **`fix-phone-access.bat`** once and allow it to make changes. It removes any rule that blocks Python and lets devices on your home network open the app. Then reload the page on your phone.

On iPhone, Safari saves files to **Files → Downloads**. To keep a video in Photos, open it in Files, tap Share, then **Save Video**.

---

## If something goes wrong

| Problem | Fix |
|---|---|
| Downloads suddenly fail or only low qualities show up | YouTube changes often. Update yt-dlp with `pip install -U yt-dlp yt-dlp-ejs`. Run it in `.venv` if you used `setup.sh`/`setup.bat`: `.venv/bin/pip …` or `.venv\Scripts\pip …`. |
| "Sign in to confirm you're not a bot" | YouTube is rate-limiting your network. Wait a while and try again. |
| The page opens on the computer but not on the phone | On Windows, run `fix-phone-access.bat` once. If the server lists more than one address, try each one: addresses from WSL, Hyper-V or a VPN don't work from a phone. Also check that the phone is on the same Wi-Fi (not a guest network or mobile data) and that you typed `http://`, not `https://`. |
| Only 360p shows and there's no MP3 option | ffmpeg isn't installed. The footer of the page shows what the server found. |
| Downloads stop when the Termux screen is off | `start.sh` already keeps the phone awake with a wake lock. Also turn off battery optimisation for Termux in Android settings. |

## Settings

Start options: `python app.py --port 8080 --host 0.0.0.0`

These environment variables are optional:

| Variable | Default | Meaning |
|---|---|---|
| `PORT` | `5000` | Port the server listens on |
| `HOST` | `0.0.0.0` | Address to listen on. Use `127.0.0.1` to allow only this device. |
| `YTDL_DOWNLOAD_DIR` | `./downloads` | Where the server keeps files until your phone has saved them |
| `YTDL_KEEP_HOURS` | `1` | Delete finished files from the server after this many hours. `0` keeps them. |
| `YTDL_MAX_PARALLEL` | `2` | How many downloads run at the same time |

## How it works

```
phone browser  ──►  app.py (Flask + waitress)  ──►  yt-dlp  ──►  YouTube
      ▲                    │                              │
      └──── file download ◄┴──── ffmpeg merge/convert ◄───┘
```

1. `POST /api/info` reads the video's details and lists the qualities it has.
2. `POST /api/download` starts a background job. The page checks `GET /api/jobs` for progress.
3. When the job finishes, `GET /api/file/<id>` sends the file to the browser, which saves it to your phone.

---

Only download videos you own or have permission to save. Respect creators' rights and YouTube's Terms of Service.
