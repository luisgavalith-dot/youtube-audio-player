# 🎵 YouTube Audio Player

A personal web app that plays YouTube videos as **audio only** — paste a URL or search, queue tracks, and listen. Built as a local web app: **FastAPI (Python) backend + React (Vite) frontend**, powered by **yt-dlp**.

## Quick start

**Backend** (terminal 1):

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

**Frontend** (terminal 2):

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173 — paste a YouTube URL, or type a query and hit **Search**.

## How it works

```
Browser (React) ──▶ FastAPI backend ── yt-dlp ──▶ YouTube
                     │
                     └── /api/stream/<id> proxies the audio bytes
                         (no CORS issues, no expired hotlinks)
```

- `GET /api/resolve?url=…` → metadata + best audio-only stream (cached in-process)
- `GET /api/stream/<video_id>` → proxied audio stream for the `<audio>` element
- `GET /api/search?query=…` → top 10 YouTube search results (yt-dlp `ytsearch`)
- `GET /api/health` → liveness check

## Technology options considered

| Option | Stack | Pros | Cons | Verdict |
|---|---|---|---|---|
| **FastAPI + React (Vite)** | Python + JS | Clean streaming proxy, easy caching, great docs, easy to extend (playlists, persistence) | Two processes to run | ✅ **Chosen** |
| **CLI player** (yt-dlp + mpv) | Python + mpv | ~30 lines of code, done in an hour | No UI, no playlist UI, no search box | Great fallback / MVP |
| **Tauri desktop app** | Rust + webview + yt-dlp | Tiny binary, native media keys, tray icon | Rust toolchain; yt-dlp integration is manual | Best "polished desktop app" option |
| **Electron app** | Node + Chromium + yt-dlp | Mature ecosystem, easy packaging | Heavy (~150 MB), higher RAM | Fine, but heavier than Tauri |
| **Flutter / React Native mobile** | Dart / JS + background audio plugin | True mobile background playback | Most work; app-store friction; background audio needs native plugins | Only if you want mobile |
| **PWA (browser-only)** | Service worker + MediaSession API | No install, works offline-ish | Can't resolve YouTube streams client-side (CORS) — still needs a small backend | Needs backend anyway |

### Key libraries

| Library | Role |
|---|---|
| **yt-dlp** | Extracts stream URLs + metadata (the engine — keep it updated, YouTube changes often) |
| **FastAPI + uvicorn** | HTTP API + streaming proxy |
| **httpx** | Upstream streaming client (async-friendly) |
| **React + Vite** | Frontend UI with instant HMR |

### Alternatives worth knowing

- **mpv as backend**: `mpv --no-video --input-ipc-server` gives you a full audio engine (gapless, EQ) controllable over a JSON socket — great for a desktop-grade player.
- **NewPipeExtractor / youtube.js**: pure-JS YouTube extraction if you ever want to drop Python.
- **Invidious / Piped instances**: self-hosted YouTube front-ends with audio-only APIs — zero extraction code, but depends on third-party instances staying up.

## Roadmap ideas

- [ ] Persist playlists (SQLite or a JSON file)
- [ ] Media-session API (lock-screen controls)
- [ ] Volume normalization (ffmpeg `loudnorm`)
- [ ] Search filters (playlists, channels)
- [ ] Keyboard shortcuts (space = play/pause, arrows = seek)

## Notes

- yt-dlp breaks occasionally when YouTube changes things — keep it updated: `pip install -U yt-dlp`
- For personal use only; respect YouTube's Terms of Service and content copyrights.
