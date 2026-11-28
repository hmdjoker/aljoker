/* Aljoker Downloader — front-end logic (no dependencies) */
(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const els = {
    form: $("urlForm"), url: $("url"), paste: $("pasteBtn"), clear: $("clearBtn"),
    fetch: $("fetchBtn"), error: $("errorBox"), warn: $("warnBox"), skeleton: $("skeleton"),
    result: $("result"), thumb: $("thumb"), duration: $("duration"), title: $("title"), sub: $("sub"),
    videoPanel: $("videoPanel"), audioPanel: $("audioPanel"), videoFormats: $("videoFormats"),
    audioFormats: $("audioFormats"), bitrates: $("bitrates"), bitrateWrap: $("bitrateWrap"),
    qualities: $("qualities"), videoHint: $("videoHint"), audioHint: $("audioHint"),
    download: $("downloadBtn"), downloadText: $("downloadText"),
    downloads: $("downloads"), jobList: $("jobList"), autoSave: $("autoSave"),
    status: $("serverStatus"), theme: $("themeBtn"), jobTpl: $("jobTpl"),
    phoneCard: $("phoneCard"), phoneQr: $("phoneQr"), phoneUrls: $("phoneUrls"), phoneTip: $("phoneTip"),
  };

  const store = {
    get(k, d) { try { const v = localStorage.getItem(k); return v === null ? d : JSON.parse(v); } catch { return d; } },
    set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* private mode */ } },
  };

  const VIDEO_INFO = {
    mp4: "Plays on every phone, PC and TV.",
    webm: "Smaller files (VP9/AV1). Best on Android & PC.",
    mkv: "Highest quality streams in any codec. Use VLC to play.",
  };
  const AUDIO_INFO = {
    mp3: "Works everywhere — cars, speakers, every music player.",
    m4a: "Original AAC audio, no quality loss. Ideal for iPhone.",
    opus: "Original YouTube audio, smallest file.",
    wav: "Uncompressed. Very large files, for editing.",
    flac: "Lossless compression. Large files.",
  };
  // Rough kbps used for size estimates of formats without a bitrate choice.
  const AUDIO_KBPS = { m4a: 130, opus: 130, wav: 1536, flac: 900 };

  const state = {
    server: null,
    info: null,
    url: "",
    kind: store.get("kind", "video"),
    vfmt: store.get("vfmt", "mp4"),
    height: null,
    qlabel: null,
    afmt: store.get("afmt", "mp3"),
    bitrate: store.get("bitrate", "192"),
    jobs: new Map(),
    autoSaved: new Set(store.get("autoSaved", [])),
    pollTimer: null,
  };

  // ---------- helpers ----------
  const fmtBytes = (b) => {
    if (!b && b !== 0) return "";
    const u = ["B", "KB", "MB", "GB", "TB"];
    let i = 0;
    while (b >= 1024 && i < u.length - 1) { b /= 1024; i++; }
    return `${b >= 100 || i === 0 ? Math.round(b) : b.toFixed(1)} ${u[i]}`;
  };
  const fmtTime = (s) => {
    if (s == null || !isFinite(s)) return "";
    s = Math.round(s);
    const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
    const mm = h ? String(m).padStart(2, "0") : m;
    return `${h ? h + ":" : ""}${mm}:${String(sec).padStart(2, "0")}`;
  };
  const fmtViews = (n) => {
    if (n == null) return "";
    try { return new Intl.NumberFormat(undefined, { notation: "compact" }).format(n) + " views"; }
    catch { return n + " views"; }
  };
  const extractUrl = (text) => {
    const m = String(text || "").match(/https?:\/\/[^\s"'<>]+/i);
    return m ? m[0] : "";
  };

  async function api(path, opts = {}) {
    const res = await fetch(path, {
      headers: opts.body ? { "Content-Type": "application/json" } : undefined, ...opts,
    });
    let data = null;
    try { data = await res.json(); } catch { /* empty body */ }
    if (!res.ok) throw new Error((data && data.error) || `Server error (${res.status})`);
    return data;
  }

  function showError(msg) {
    els.error.hidden = !msg;
    els.error.querySelector("span").textContent = msg || "";
  }

  function chip(label, active, onClick, disabled = false) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "chip" + (active ? " active" : "");
    b.textContent = label;
    b.disabled = disabled;
    b.setAttribute("aria-pressed", String(active));
    b.addEventListener("click", onClick);
    return b;
  }

  // ---------- server status ----------
  async function loadStatus() {
    try {
      state.server = await api("/api/status");
      const s = state.server;
      const js = s.js_runtimes.length ? s.js_runtimes.join(", ") : "none";
      els.status.innerHTML = "";
      const dot = document.createElement("span");
      dot.className = "dot" + (s.ffmpeg ? "" : " bad");
      els.status.append(dot, `Server online · ffmpeg ${s.ffmpeg ? "✓" : "✗"} · JS: ${js} · yt-dlp ${s.yt_dlp}`);
      const warns = [];
      if (!s.ffmpeg) warns.push("ffmpeg isn't installed on the server, so only basic quality (no HD merge, no MP3 conversion) is available.");
      if (!s.js_runtimes.length) warns.push("No JavaScript runtime (node or deno) found on the server — YouTube may only offer a few formats.");
      els.warn.hidden = !warns.length;
      els.warn.querySelector("span").textContent = warns.join(" ");
      renderPhoneCard(s);
    } catch {
      els.status.innerHTML = '<span class="dot bad"></span>Can’t reach the server. Is it still running?';
    }
  }

  // ---------- "open on your phone" card (only on the computer running the server) ----------
  function renderPhoneCard(s) {
    const onServer = ["localhost", "127.0.0.1", "[::1]", "::1"].includes(location.hostname);
    const urls = s.phone_urls || [];
    els.phoneCard.hidden = !onServer || !urls.length;
    if (els.phoneCard.hidden) return;
    els.phoneTip.hidden = !s.windows;
    const select = (i) => {
      els.phoneQr.src = `/qr/${i}.svg`;
      els.phoneUrls.querySelectorAll("button").forEach((b, j) => b.classList.toggle("active", i === j));
    };
    els.phoneUrls.replaceChildren(...urls.map((u, i) => {
      const li = document.createElement("li");
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = u;
      b.title = i ? "Try this address if the first one doesn't load" : "Most likely address";
      b.addEventListener("click", () => select(i));
      li.append(b);
      return li;
    }));
    els.phoneQr.onload = () => { els.phoneQr.hidden = false; };
    els.phoneQr.onerror = () => { els.phoneQr.hidden = true; };
    select(0);
  }

  // ---------- fetch video info ----------
  async function fetchInfo(e) {
    if (e) e.preventDefault();
    const url = extractUrl(els.url.value) || els.url.value.trim();
    if (!url) { showError("Paste a YouTube link first."); els.url.focus(); return; }
    if (!/^https?:\/\//i.test(url)) { showError("That doesn't look like a link. It should start with https://"); return; }
    els.url.value = url;
    syncFieldButtons();
    showError("");
    els.url.blur();
    els.fetch.classList.add("loading");
    els.fetch.disabled = true;
    els.fetch.querySelector(".btn-text").textContent = "Looking up video…";
    els.result.hidden = true;
    els.skeleton.hidden = false;
    try {
      const info = await api("/api/info", { method: "POST", body: JSON.stringify({ url }) });
      state.info = info;
      state.url = info.webpage_url || url;
      renderInfo();
    } catch (err) {
      showError(err.message);
    } finally {
      els.skeleton.hidden = true;
      els.fetch.classList.remove("loading");
      els.fetch.disabled = false;
      els.fetch.querySelector(".btn-text").textContent = "Get video";
    }
  }

  function renderInfo() {
    const i = state.info;
    els.thumb.hidden = !i.thumbnail;
    if (i.thumbnail) els.thumb.src = i.thumbnail; else els.thumb.removeAttribute("src");
    els.duration.textContent = i.is_live ? "LIVE" : fmtTime(i.duration);
    els.duration.hidden = !i.duration && !i.is_live;
    els.title.textContent = i.title;
    els.sub.textContent = [i.uploader, fmtViews(i.views)].filter(Boolean).join(" · ");

    // Default quality: 1080p if available, otherwise the best below it.
    const qs = i.qualities;
    const pick = qs.find((q) => q.label === "1080p") || qs.find((q) => parseInt(q.label) < 1080) || qs[0];
    state.height = pick ? pick.height : null;
    state.qlabel = pick ? pick.label : null;

    if (!qs.length && state.kind === "video") state.kind = "audio";
    els.result.hidden = false;
    render();
    els.result.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  // ---------- options UI ----------
  function render() {
    const s = state.server || { ffmpeg: true, video_containers: ["mp4", "webm", "mkv"], audio_formats: ["mp3", "m4a", "opus", "wav", "flac"], audio_bitrates: ["320", "256", "192", "128", "96"] };
    const hasVideo = state.info && state.info.qualities.length;

    document.querySelectorAll(".seg").forEach((b) => {
      const on = b.dataset.kind === state.kind;
      b.classList.toggle("active", on);
      b.setAttribute("aria-selected", String(on));
      if (b.dataset.kind === "video") b.disabled = !hasVideo;
    });
    els.videoPanel.hidden = state.kind !== "video";
    els.audioPanel.hidden = state.kind !== "audio";

    // Video formats
    if (!s.ffmpeg) state.vfmt = "mp4";
    els.videoFormats.replaceChildren(...s.video_containers.map((f) =>
      chip(f.toUpperCase(), state.vfmt === f, () => { state.vfmt = f; store.set("vfmt", f); render(); }, !s.ffmpeg && f !== "mp4")));
    els.videoHint.textContent = VIDEO_INFO[state.vfmt] || "";

    // Qualities
    if (state.info) {
      els.qualities.replaceChildren(...state.info.qualities.map((q) => {
        const b = document.createElement("button");
        b.type = "button";
        b.setAttribute("role", "radio");
        const on = q.height === state.height && q.label === state.qlabel;
        b.setAttribute("aria-checked", String(on));
        b.className = "q" + (on ? " active" : "");
        b.innerHTML = '<span class="radio"></span><span class="q-label"></span><span class="q-tags"></span><span class="q-size"></span>';
        b.querySelector(".q-label").textContent = q.label;
        b.querySelector(".q-tags").append(...q.tags.map((t) => {
          const el = document.createElement("span");
          el.className = "tag" + (t === "HD" || t === "UHD" ? " hd" : "");
          el.textContent = t;
          return el;
        }));
        b.querySelector(".q-size").textContent = q.size ? "~" + fmtBytes(q.size) : "";
        b.addEventListener("click", () => { state.height = q.height; state.qlabel = q.label; render(); });
        return b;
      }));
    }

    // Audio formats
    const afmts = s.ffmpeg ? s.audio_formats : ["m4a"];
    if (!afmts.includes(state.afmt)) state.afmt = afmts[0];
    els.audioFormats.replaceChildren(...afmts.map((f) =>
      chip(f.toUpperCase(), state.afmt === f, () => { state.afmt = f; store.set("afmt", f); render(); })));
    const hasBitrate = s.ffmpeg && state.afmt === "mp3";
    els.bitrateWrap.hidden = !hasBitrate;
    els.bitrates.replaceChildren(...s.audio_bitrates.map((br) =>
      chip(`${br} kbps`, state.bitrate === br, () => { state.bitrate = br; store.set("bitrate", br); render(); })));

    let hint = s.ffmpeg ? AUDIO_INFO[state.afmt] : "Original audio stream (install ffmpeg on the server for MP3 and other formats).";
    const dur = state.info && state.info.duration;
    if (dur) {
      const kbps = hasBitrate ? +state.bitrate : AUDIO_KBPS[state.afmt];
      const est = kbps ? dur * kbps * 125 : state.info.audio_size_native;
      if (est) hint += ` Estimated size ~${fmtBytes(est)}.`;
    }
    els.audioHint.textContent = hint;

    // Download button label
    els.downloadText.textContent = state.kind === "video"
      ? `Download ${state.vfmt.toUpperCase()}${state.qlabel ? " · " + state.qlabel : ""}`
      : `Download ${state.afmt.toUpperCase()}${hasBitrate ? " · " + state.bitrate + " kbps" : ""}`;
  }

  async function startDownload() {
    if (!state.info) return;
    const body = {
      url: state.url, kind: state.kind, title: state.info.title, thumbnail: state.info.thumbnail,
    };
    if (state.kind === "video") Object.assign(body, { format: state.vfmt, height: state.height, quality_label: state.qlabel });
    else Object.assign(body, { format: state.afmt, bitrate: state.bitrate });

    els.download.disabled = true;
    try {
      const job = await api("/api/download", { method: "POST", body: JSON.stringify(body) });
      upsertJob(job);
      showError("");
      els.downloads.hidden = false;
      els.downloads.scrollIntoView({ behavior: "smooth", block: "start" });
      schedulePoll(300);
    } catch (err) {
      showError(err.message);
    } finally {
      setTimeout(() => { els.download.disabled = false; }, 600);
    }
  }

  // ---------- jobs ----------
  const ACTIVE = new Set(["queued", "starting", "downloading", "processing"]);

  function statusText(j) {
    if (j.status === "downloading") {
      const parts = [`${Math.floor(j.percent)}%`];
      if (j.speed) parts.push(fmtBytes(j.speed) + "/s");
      if (j.eta != null) parts.push(fmtTime(j.eta) + " left");
      return (j.message && j.message !== "Downloading" ? j.message + " · " : "") + parts.join(" · ");
    }
    if (j.status === "done") return `${j.message || "Ready"}${j.size ? " · " + fmtBytes(j.size) : ""}`;
    return j.message || j.status;
  }

  function upsertJob(j) {
    const prev = state.jobs.get(j.id);
    state.jobs.set(j.id, { ...j, el: prev && prev.el });
    const rec = state.jobs.get(j.id);
    if (!rec.el) {
      rec.el = els.jobTpl.content.firstElementChild.cloneNode(true);
      rec.el.querySelector(".job-cancel").addEventListener("click", () => cancelJob(j.id));
      rec.el.querySelector(".job-remove").addEventListener("click", () => removeJob(j.id));
      const img = rec.el.querySelector(".job-thumb img");
      img.addEventListener("error", () => { img.hidden = true; });
      els.jobList.prepend(rec.el);
    }
    const el = rec.el;
    el.className = "job " + j.status;
    if (j.kind === "audio") el.querySelector(".job-thumb use").setAttribute("href", "#i-music");
    const img = el.querySelector(".job-thumb img");
    if (j.thumbnail && img.getAttribute("src") !== j.thumbnail) { img.src = j.thumbnail; img.hidden = false; }
    el.querySelector(".job-title").textContent = j.title;
    el.querySelector(".job-label").textContent = j.label;
    el.querySelector(".job-status").textContent = statusText(j);
    el.querySelector(".bar span").style.width = `${j.status === "error" || j.status === "cancelled" ? 100 : j.percent}%`;
    const save = el.querySelector(".btn-save");
    save.hidden = j.status !== "done";
    if (j.status === "done") save.href = `/api/file/${j.id}`;
    el.querySelector(".job-cancel").hidden = !ACTIVE.has(j.status);
    el.querySelector(".job-remove").hidden = ACTIVE.has(j.status);

    // Auto-save: only for jobs that finish while this page is open.
    if (j.status === "done" && prev && prev.status !== "done" && els.autoSave.checked && !state.autoSaved.has(j.id)) {
      state.autoSaved.add(j.id);
      store.set("autoSaved", [...state.autoSaved].slice(-50));
      save.click();
    }
    els.downloads.hidden = state.jobs.size === 0;
  }

  async function cancelJob(id) {
    try { await api(`/api/jobs/${id}/cancel`, { method: "POST" }); } catch { /* ignore */ }
    schedulePoll(100);
  }

  async function removeJob(id) {
    try { await api(`/api/jobs/${id}`, { method: "DELETE" }); } catch { /* already gone */ }
    const rec = state.jobs.get(id);
    if (rec && rec.el) rec.el.remove();
    state.jobs.delete(id);
    els.downloads.hidden = state.jobs.size === 0;
  }

  async function poll() {
    state.pollTimer = null;
    try {
      const list = await api("/api/jobs");
      const ids = new Set(list.map((j) => j.id));
      for (const [id, rec] of state.jobs) if (!ids.has(id)) { rec.el && rec.el.remove(); state.jobs.delete(id); }
      list.slice().reverse().forEach(upsertJob);
      els.downloads.hidden = state.jobs.size === 0;
    } catch { /* server hiccup; try again */ }
    const anyActive = [...state.jobs.values()].some((j) => ACTIVE.has(j.status));
    schedulePoll(anyActive ? 800 : (document.hidden ? 0 : 8000));
  }

  function schedulePoll(ms) {
    if (state.pollTimer) clearTimeout(state.pollTimer);
    if (ms > 0) state.pollTimer = setTimeout(poll, ms);
  }

  // ---------- input helpers ----------
  const canReadClipboard = !!(navigator.clipboard && navigator.clipboard.readText && window.isSecureContext);
  function syncFieldButtons() {
    const has = !!els.url.value;
    els.clear.hidden = !has;
    els.paste.hidden = has || !canReadClipboard;
  }

  els.url.addEventListener("input", syncFieldButtons);
  els.url.addEventListener("paste", () => setTimeout(() => { if (extractUrl(els.url.value)) fetchInfo(); }, 0));
  els.clear.addEventListener("click", () => { els.url.value = ""; syncFieldButtons(); els.url.focus(); });
  els.paste.addEventListener("click", async () => {
    try {
      const text = await navigator.clipboard.readText();
      const url = extractUrl(text);
      if (!url) { showError("No link found on your clipboard."); return; }
      els.url.value = url;
      syncFieldButtons();
      fetchInfo();
    } catch { els.url.focus(); }
  });
  els.thumb.addEventListener("error", () => { els.thumb.hidden = true; });
  els.form.addEventListener("submit", fetchInfo);
  els.download.addEventListener("click", startDownload);
  document.querySelectorAll(".seg").forEach((b) => b.addEventListener("click", () => {
    state.kind = b.dataset.kind; store.set("kind", state.kind); render();
  }));
  els.autoSave.checked = store.get("autoSave", true);
  els.autoSave.addEventListener("change", () => store.set("autoSave", els.autoSave.checked));
  document.addEventListener("visibilitychange", () => { if (!document.hidden) schedulePoll(50); });

  // Theme toggle
  els.theme.addEventListener("click", () => {
    const root = document.documentElement;
    const dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
    root.dataset.theme = dark ? "light" : "dark";
    try { localStorage.setItem("theme", root.dataset.theme); } catch { /* ignore */ }
  });

  // Links shared from the YouTube app (PWA share target) or ?url=… in the address
  const params = new URLSearchParams(location.search);
  const shared = extractUrl(params.get("url")) || extractUrl(params.get("text")) || extractUrl(params.get("title"));
  if (shared) {
    els.url.value = shared;
    history.replaceState(null, "", location.pathname);
  }

  syncFieldButtons();
  loadStatus().then(() => { render(); if (shared) fetchInfo(); });
  poll();

  if ("serviceWorker" in navigator && window.isSecureContext) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }
})();
