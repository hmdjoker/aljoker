#!/usr/bin/env python3
"""Aljoker Downloader - a small local web server for downloading YouTube
videos and audio in different formats. Open it from your phone's browser.

Run:  python app.py            (then open the printed address on your phone)
Opts: python app.py --port 8080 --host 0.0.0.0
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import socket
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from flask import Flask, abort, jsonify, render_template, request, send_file

try:
    import yt_dlp
    from yt_dlp.utils import DownloadError
except ImportError:  # pragma: no cover - friendly message for first-time users
    sys.exit("yt-dlp is not installed. Run:  pip install -r requirements.txt")

BASE_DIR = Path(__file__).resolve().parent
DOWNLOAD_DIR = Path(os.environ.get("YTDL_DOWNLOAD_DIR", BASE_DIR / "downloads")).resolve()
KEEP_HOURS = float(os.environ.get("YTDL_KEEP_HOURS", "1"))  # 0 = keep forever
MAX_PARALLEL = int(os.environ.get("YTDL_MAX_PARALLEL", "2"))

VIDEO_CONTAINERS = ("mp4", "webm", "mkv")
AUDIO_FORMATS = ("mp3", "m4a", "opus", "wav", "flac")
AUDIO_BITRATES = ("320", "256", "192", "128", "96")
LADDER = (4320, 2160, 1440, 1080, 720, 480, 360, 240, 144)
LABELS = {4320: "8K", 2160: "4K", 1440: "2K"}

app = Flask(__name__)
app.json.ensure_ascii = False


# --------------------------------------------------------------------------- #
# Environment detection
# --------------------------------------------------------------------------- #
def find_ffmpeg() -> str | None:
    """System ffmpeg, or the bundled one from the optional imageio-ffmpeg package."""
    path = shutil.which("ffmpeg")
    if path:
        return path
    try:
        import imageio_ffmpeg  # type: ignore

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


FFMPEG = find_ffmpeg()
# YouTube needs a JavaScript runtime to unlock most formats. Enable whatever is installed.
JS_RUNTIMES = [name for name, exe in (("deno", "deno"), ("node", "node"),
                                      ("quickjs", "qjs"), ("bun", "bun"))
               if shutil.which(exe)]


def base_args() -> list[str]:
    args = ["--no-playlist", "--no-warnings", "--no-color"]
    for rt in JS_RUNTIMES:
        args += ["--js-runtimes", rt]
    if FFMPEG:
        args += ["--ffmpeg-location", FFMPEG]
    return args


def ydl_options(extra_args: list[str]) -> dict:
    opts = yt_dlp.parse_options(base_args() + extra_args).ydl_opts
    opts.update(quiet=True, noprogress=True, ignoreerrors=False)
    return opts


# --------------------------------------------------------------------------- #
# Video info
# --------------------------------------------------------------------------- #
def _size(fmt: dict | None) -> int | None:
    if not fmt:
        return None
    return fmt.get("filesize") or fmt.get("filesize_approx")


QUALITY_RE = re.compile(r"(\d{3,4})p")
MERGE_PART_RE = re.compile(r"\.f[\w-]+\.\w+$")


def quality_of(f: dict) -> int:
    """YouTube-style quality number (1080 for a 1920x1080 video *and* a 1080x1920 Short)."""
    m = QUALITY_RE.match(f.get("format_note") or "")
    if m:
        return int(m.group(1))
    w, h = f.get("width") or 0, f.get("height") or 0
    short = min(w, h) if w and h else (h or w)
    return min(LADDER, key=lambda x: abs(x - short))


def summarize(info: dict) -> dict:
    formats = info.get("formats") or []
    audio_only = [f for f in formats if f.get("vcodec") == "none" and f.get("acodec") not in (None, "none")]
    best_audio = max(audio_only, key=lambda f: f.get("abr") or f.get("tbr") or 0, default=None)

    groups: dict[int, dict] = {}
    for f in formats:
        if not f.get("height") or f.get("vcodec") in (None, "none"):
            continue
        if not FFMPEG and f.get("acodec") in (None, "none"):
            continue  # without ffmpeg only streams that already contain audio are usable
        q = quality_of(f)
        g = groups.setdefault(q, {"height": 0, "fps": 0, "size": None, "hdr": False})
        g["height"] = max(g["height"], f["height"])  # the raw height used in the format filter
        g["fps"] = max(g["fps"], int(f.get("fps") or 0))
        g["hdr"] = g["hdr"] or (f.get("dynamic_range") or "SDR") != "SDR"
        size = _size(f)
        if size and f.get("acodec") in (None, "none"):
            size += _size(best_audio) or 0
        if size and (g["size"] is None or size > g["size"]):
            g["size"] = size

    qualities = []
    for q in sorted(groups, reverse=True):
        g = groups[q]
        tags = []
        if q >= 720:
            tags.append("UHD" if q >= 2160 else "HD")
        if g["fps"] > 30:
            tags.append(f"{g['fps']}fps")
        if g["hdr"]:
            tags.append("HDR")
        qualities.append({"height": g["height"], "label": LABELS.get(q, f"{q}p"),
                          "tags": tags, "size": g["size"]})

    if not qualities and any(f.get("vcodec") != "none" and (FFMPEG or f.get("acodec") != "none")
                             for f in formats):
        # e.g. a direct video link without resolution info: offer a single "best" choice
        qualities.append({"height": None, "label": "Best", "tags": [],
                          "size": max((_size(f) or 0 for f in formats), default=0) or None})

    return {
        "id": info.get("id"),
        "title": info.get("title") or "video",
        "uploader": info.get("uploader") or info.get("channel"),
        "duration": info.get("duration") or 0,
        "views": info.get("view_count"),
        "thumbnail": info.get("thumbnail"),
        "webpage_url": info.get("webpage_url") or info.get("original_url"),
        "is_live": bool(info.get("is_live")),
        "qualities": qualities,
        "audio_size_native": _size(best_audio),
    }


# --------------------------------------------------------------------------- #
# Format selection
# --------------------------------------------------------------------------- #
def video_args(height: int | None, container: str) -> list[str]:
    if not FFMPEG:  # single-file streams only (usually up to 360p/720p)
        cap = f"[height<={height}]" if height else ""
        return ["-f", f"b{cap}[ext={container}]/b{cap}/b"]

    exact = f"[height={height}]" if height else ""
    cap = f"[height<={height}]" if height else ""
    if container == "mp4":
        # Prefer H.264 + AAC: plays everywhere (Android, iPhone, Windows, TVs).
        chain = [f"bv{exact}[vcodec^=avc1]+ba[ext=m4a]",
                 f"bv{exact}[ext=mp4]+ba[ext=m4a]",
                 f"bv{exact}+ba[ext=m4a]",
                 f"bv{exact}+ba",
                 f"bv{cap}+ba", f"b{cap}", "bv+ba/b"]
        merge = "mp4"
    elif container == "webm":
        chain = [f"bv{exact}[ext=webm]+ba[ext=webm]",
                 f"bv{exact}+ba", f"bv{cap}[ext=webm]+ba[ext=webm]",
                 f"bv{cap}+ba", f"b{cap}", "bv+ba/b"]
        merge = "webm/mkv"
    else:  # mkv accepts any codec, so just take the best streams
        chain = [f"bv{exact}+ba", f"bv{cap}+ba", f"b{cap}", "bv+ba/b"]
        merge = "mkv"
    args = ["-f", "/".join(chain), "--merge-output-format", merge, "--embed-metadata"]
    if container == "mp4":
        args += ["--remux-video", "mp4"]
    elif container == "mkv":
        args += ["--remux-video", "mkv"]
    return args


def audio_args(fmt: str, bitrate: str) -> list[str]:
    if not FFMPEG:  # no conversion possible: deliver the original audio stream
        return ["-f", "ba[ext=m4a]/ba/b"]
    args = ["-f", "ba/b", "-x", "--audio-format", fmt, "--embed-metadata"]
    if fmt == "mp3":  # the others keep YouTube's original quality (M4A/OPUS are copied, not re-encoded)
        args += ["--audio-quality", f"{bitrate}K"]
    if fmt in ("mp3", "m4a", "opus", "flac"):
        args += ["--embed-thumbnail"]
    return args


# --------------------------------------------------------------------------- #
# Jobs
# --------------------------------------------------------------------------- #
class Cancelled(Exception):
    pass


jobs: dict[str, dict] = {}
jobs_lock = threading.Lock()
executor = ThreadPoolExecutor(max_workers=MAX_PARALLEL)


def public_job(job: dict) -> dict:
    return {k: v for k, v in job.items() if not k.startswith("_")}


def update(job_id: str, **fields) -> None:
    with jobs_lock:
        if job_id in jobs:
            jobs[job_id].update(fields)


def run_job(job_id: str, url: str, args: list[str]) -> None:
    job = jobs[job_id]
    if job["_cancel"].is_set():
        update(job_id, status="cancelled", message="Cancelled")
        return
    out_dir = DOWNLOAD_DIR / job_id
    out_dir.mkdir(parents=True, exist_ok=True)
    state = {"part": 0, "seen": set()}

    def progress_hook(d: dict) -> None:
        if job["_cancel"].is_set():
            raise Cancelled()
        fname = d.get("filename") or ""
        if fname not in state["seen"]:
            state["seen"].add(fname)
            state["part"] = len(state["seen"])
        if d["status"] == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            done = d.get("downloaded_bytes") or 0
            pct = (done / total * 100) if total else 0
            # Video + audio are two separate downloads (named "*.f<id>.<ext>") merged afterwards.
            parts = 2 if MERGE_PART_RE.search(fname) else 1
            overall = ((min(state["part"], parts) - 1) * 100 + pct) / parts
            update(job_id, status="downloading", percent=round(min(overall, 99.0), 1),
                   speed=d.get("speed"), eta=d.get("eta"), downloaded=done, total=total,
                   message=(f"Downloading part {state['part']}/{parts}" if parts > 1 else "Downloading"))
        elif d["status"] == "finished":
            update(job_id, speed=None, eta=None)

    def pp_hook(d: dict) -> None:
        if d["status"] == "started":
            name = d.get("postprocessor", "")
            msg = {"Merger": "Merging video + audio", "ExtractAudio": "Converting audio",
                   "EmbedThumbnail": "Adding cover art", "Metadata": "Adding tags",
                   "VideoRemuxer": "Finalizing"}.get(name, "Processing")
            update(job_id, status="processing", message=msg, percent=99.0, speed=None, eta=None)

    opts = ydl_options(args + ["-o", str(out_dir / "%(title).150B [%(id)s].%(ext)s")])
    opts["progress_hooks"] = [progress_hook]
    opts["postprocessor_hooks"] = [pp_hook]

    update(job_id, status="starting", message="Starting…")
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
        if job["_cancel"].is_set():
            raise Cancelled()
        path = None
        for rd in (info or {}).get("requested_downloads") or []:
            fp = rd.get("filepath")
            if fp and Path(fp).exists():
                path = Path(fp)
        finish(job_id, path or find_output(out_dir))
    except Exception as e:  # noqa: BLE001 - report every failure to the UI
        if job["_cancel"].is_set() or isinstance(e, Cancelled):
            update(job_id, status="cancelled", message="Cancelled")
            shutil.rmtree(out_dir, ignore_errors=True)
            return
        # If only a finishing touch failed (e.g. cover art), the file is still fine: keep it.
        out = find_output(out_dir) if job.get("status") == "processing" else None
        if out:
            finish(job_id, out, note="Ready (some extras like cover art were skipped)")
        else:
            update(job_id, status="error", message=clean_error(e))
            shutil.rmtree(out_dir, ignore_errors=True)


def find_output(out_dir: Path) -> Path | None:
    """Largest finished media file in a job folder (ignores partial files and thumbnails)."""
    if not out_dir.is_dir():
        return None
    files = [f for f in out_dir.iterdir() if f.is_file()
             and not re.search(r"\.(part|ytdl|temp|webp|jpe?g|png)$|\.f\d+\.\w+$|\.part-Frag", f.name)]
    return max(files, key=lambda f: f.stat().st_size, default=None)


def finish(job_id: str, path: Path | None, note: str = "Ready") -> None:
    if not path:
        raise RuntimeError("Download finished but no file was produced")
    update(job_id, status="done", percent=100.0, message=note, filename=path.name,
           size=path.stat().st_size, _path=str(path), speed=None, eta=None,
           finished_at=time.time())


def clean_error(e: Exception) -> str:
    msg = str(e).replace("ERROR: ", "").strip()
    msg = re.sub(r"^\[[\w:]+\] [\w-]+: ", "", msg)      # "[youtube] abc123: " prefix
    msg = re.sub(r"\s*\(caused by .*$", "", msg, flags=re.S)  # Python exception details
    msg = re.sub(r";? ?please report this issue.*$", "", msg, flags=re.S | re.I)
    if "Sign in to confirm" in msg:
        return "YouTube asked for a sign-in / bot check. Try again later or update yt-dlp."
    if "Requested format is not available" in msg:
        return ("This quality isn't available without ffmpeg. Install ffmpeg on the server to unlock HD and MP3."
                if not FFMPEG else "That quality isn't available for this video. Pick another one.")
    if "Unsupported URL" in msg:
        return "That link is not supported. Paste a YouTube video link."
    if "Video unavailable" in msg or "Private video" in msg:
        return "This video is unavailable or private."
    if "ffmpeg" in msg.lower() and not FFMPEG:
        return "ffmpeg is required for this format. Install ffmpeg and restart the server."
    return msg[:400] or e.__class__.__name__


def cleanup_loop() -> None:
    """Delete finished downloads after YTDL_KEEP_HOURS (they're already saved on the phone)."""
    while True:
        if KEEP_HOURS > 0:
            cutoff = time.time() - KEEP_HOURS * 3600
            with jobs_lock:
                stale = [jid for jid, j in jobs.items()
                         if j["status"] in ("done", "error", "cancelled") and j["created_at"] < cutoff]
                for jid in stale:
                    jobs.pop(jid, None)
                active = set(jobs)
            for d in DOWNLOAD_DIR.iterdir():  # includes leftovers from earlier runs
                if (d.is_dir() and re.fullmatch(r"[0-9a-f]{12}", d.name) and d.name not in active
                        and d.stat().st_mtime < cutoff):
                    shutil.rmtree(d, ignore_errors=True)
            for jid in stale:
                shutil.rmtree(DOWNLOAD_DIR / jid, ignore_errors=True)
        time.sleep(300)


# --------------------------------------------------------------------------- #
# Routes
# --------------------------------------------------------------------------- #
@app.get("/")
def index():
    return render_template("index.html")


@app.get("/manifest.webmanifest")
def manifest():
    return app.send_static_file("manifest.webmanifest"), 200, {
        "Content-Type": "application/manifest+json"}


@app.get("/sw.js")
def service_worker():
    resp = app.send_static_file("sw.js")
    resp.headers["Service-Worker-Allowed"] = "/"
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@app.get("/api/status")
def status():
    return jsonify(ffmpeg=bool(FFMPEG), js_runtimes=JS_RUNTIMES,
                   yt_dlp=yt_dlp.version.__version__,
                   video_containers=VIDEO_CONTAINERS, audio_formats=AUDIO_FORMATS,
                   audio_bitrates=AUDIO_BITRATES, phone_urls=PHONE_URLS,
                   windows=sys.platform == "win32")


@app.get("/qr/<int:index>.svg")
def phone_qr(index: int):
    """QR code of one of the phone addresses, shown on the computer's screen."""
    if not 0 <= index < len(PHONE_URLS):
        abort(404)
    try:
        import qrcode
        import qrcode.image.svg
    except ImportError:
        abort(404)
    img = qrcode.make(PHONE_URLS[index], image_factory=qrcode.image.svg.SvgPathImage, border=2)
    return img.to_string(encoding="unicode"), 200, {"Content-Type": "image/svg+xml",
                                                   "Cache-Control": "no-cache"}


@app.post("/api/info")
def info():
    url = ((request.get_json(silent=True) or {}).get("url") or "").strip()
    if not url.startswith(("http://", "https://")):
        return jsonify(error="Please paste a valid link (starting with https://)"), 400
    try:
        with yt_dlp.YoutubeDL(ydl_options(["--skip-download", "--flat-playlist"])) as ydl:
            data = ydl.extract_info(url, download=False)
    except DownloadError as e:
        return jsonify(error=clean_error(e)), 422
    except Exception as e:  # noqa: BLE001
        return jsonify(error=clean_error(e)), 500
    if data.get("_type") == "playlist":
        return jsonify(error="Playlists aren't supported - open a single video and copy its link."), 422
    return jsonify(summarize(data))


@app.post("/api/download")
def download():
    body = request.get_json(silent=True) or {}
    url = (body.get("url") or "").strip()
    kind = body.get("kind")
    if not url.startswith(("http://", "https://")):
        return jsonify(error="Invalid link"), 400

    if kind == "audio":
        fmt = body.get("format", "mp3")
        bitrate = str(body.get("bitrate", "192"))
        if fmt not in AUDIO_FORMATS or bitrate not in AUDIO_BITRATES:
            return jsonify(error="Unknown audio format"), 400
        args = audio_args(fmt, bitrate)
        label = (fmt.upper() + (f" · {bitrate} kbps" if fmt == "mp3" else "")) if FFMPEG else "Audio (original)"
    elif kind == "video":
        container = body.get("format", "mp4")
        height = body.get("height")
        try:
            height = int(height) if height is not None else None
        except (TypeError, ValueError):
            height = -1
        if container not in VIDEO_CONTAINERS or (height is not None and not 1 <= height <= 10000):
            return jsonify(error="Unknown video format"), 400
        args = video_args(height, container)
        qlabel = str(body.get("quality_label") or (f"{height}p" if height else "Best"))[:12]
        label = f"{container.upper()} · {qlabel}"
    else:
        return jsonify(error="kind must be 'video' or 'audio'"), 400

    job_id = uuid.uuid4().hex[:12]
    job = {"id": job_id, "url": url, "title": body.get("title") or url, "kind": kind,
           "label": label, "thumbnail": body.get("thumbnail"),
           "status": "queued", "message": "Waiting in queue…", "percent": 0.0,
           "speed": None, "eta": None, "filename": None, "size": None,
           "created_at": time.time(), "_cancel": threading.Event()}
    with jobs_lock:
        jobs[job_id] = job
    executor.submit(run_job, job_id, url, args)
    return jsonify(public_job(job)), 201


@app.get("/api/jobs")
def list_jobs():
    with jobs_lock:
        data = [public_job(j) for j in sorted(jobs.values(), key=lambda j: -j["created_at"])]
    return jsonify(data)


@app.get("/api/jobs/<job_id>")
def get_job(job_id: str):
    with jobs_lock:
        job = jobs.get(job_id)
        if not job:
            abort(404)
        return jsonify(public_job(job))


@app.post("/api/jobs/<job_id>/cancel")
def cancel_job(job_id: str):
    with jobs_lock:
        job = jobs.get(job_id)
        if not job:
            abort(404)
        job["_cancel"].set()
        if job["status"] == "queued":
            job.update(status="cancelled", message="Cancelled")
    return jsonify(ok=True)


@app.delete("/api/jobs/<job_id>")
def delete_job(job_id: str):
    with jobs_lock:
        job = jobs.pop(job_id, None)
    if not job:
        abort(404)
    job["_cancel"].set()
    shutil.rmtree(DOWNLOAD_DIR / job_id, ignore_errors=True)
    return jsonify(ok=True)


@app.get("/api/file/<job_id>")
def get_file(job_id: str):
    with jobs_lock:
        job = jobs.get(job_id)
        path = job.get("_path") if job else None
    if not path or not Path(path).exists():
        abort(404)
    return send_file(path, as_attachment=True, download_name=Path(path).name,
                     conditional=True, max_age=0)


# --------------------------------------------------------------------------- #
# Startup
# --------------------------------------------------------------------------- #
def lan_ips() -> list[str]:
    """This computer's IPv4 addresses, the one used for the internet (usually Wi-Fi) first.

    PCs often have extra virtual adapters (WSL, Hyper-V, VirtualBox, VPNs) whose
    addresses a phone can't reach, so we list every candidate."""
    found = []
    for target in ("8.8.8.8", "10.255.255.255"):  # UDP connect sends no packets
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect((target, 80))
            found.append(s.getsockname()[0])
        except OSError:
            pass
        finally:
            s.close()
    try:
        found += [i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
    except OSError:
        pass
    ips: list[str] = []
    for ip in found:
        if ip not in ips and not ip.startswith(("127.", "169.254.", "0.")):
            ips.append(ip)
    return ips


PHONE_URLS: list[str] = []  # filled in at startup


def print_banner(host: str, port: int) -> None:
    print("\n  Aljoker Downloader is running\n")
    print(f"   On this device:  http://127.0.0.1:{port}")
    if PHONE_URLS:
        print(f"   On your phone:   {PHONE_URLS[0]}   (same Wi-Fi)")
        for url in PHONE_URLS[1:]:
            print(f"   ...or try:       {url}")
        try:
            import qrcode  # optional

            qr = qrcode.QRCode(border=1)
            qr.add_data(PHONE_URLS[0])
            print("\n   Scan with your phone camera:")
            qr.print_ascii(invert=True)
        except Exception:
            pass
        if sys.platform == "win32":
            print("   Phone can't connect? Run  fix-phone-access.bat  once (it allows the app through")
            print("   the Windows firewall), then reload the page on your phone.")
    print(f"\n   ffmpeg: {'found' if FFMPEG else 'NOT FOUND - only basic formats available'}")
    print(f"   JS runtime: {', '.join(JS_RUNTIMES) if JS_RUNTIMES else 'none (install node or deno for full YouTube support)'}")
    print(f"   yt-dlp: {yt_dlp.version.__version__}")
    print("\n   Press Ctrl+C to stop.\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Local YouTube downloader web server")
    parser.add_argument("--host", default=os.environ.get("HOST", "0.0.0.0"),
                        help="0.0.0.0 = reachable from your phone on the same Wi-Fi (default)")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "5000")))
    a = parser.parse_args()

    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    if a.host in ("0.0.0.0", "::"):
        PHONE_URLS[:] = [f"http://{ip}:{a.port}" for ip in lan_ips()]
    threading.Thread(target=cleanup_loop, daemon=True).start()
    print_banner(a.host, a.port)
    try:
        from waitress import serve

        serve(app, host=a.host, port=a.port, threads=8, _quiet=True)
    except ImportError:
        app.run(host=a.host, port=a.port, threaded=True)


if __name__ == "__main__":
    main()
