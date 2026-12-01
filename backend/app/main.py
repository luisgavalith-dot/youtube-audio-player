"""
YouTube Audio Player — FastAPI backend.

Resolves YouTube URLs to direct audio stream URLs via yt-dlp and
proxies the audio so the browser can play it without CORS issues.

Run:  uvicorn app.main:app --reload --port 8000
"""
from __future__ import annotations

import asyncio
import re
import urllib.parse
import urllib.request
from functools import lru_cache
from typing import Optional

import httpx
import yt_dlp
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from .auth import create_token, get_current_user, verify_credentials

app = FastAPI(title="YouTube Audio Player", version="0.2.0")

# Allow the Vite dev server (and any local origin) to call the API.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_YT_ID_RE = re.compile(r"(?:v=|youtu\.be/|shorts/|embed/)([A-Za-z0-9_-]{11})")


def extract_video_id(url: str) -> Optional[str]:
    match = _YT_ID_RE.search(url)
    if match:
        return match.group(1)
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", url.strip()):
        return url.strip()
    return None


@lru_cache(maxsize=256)
def _resolve_cached(video_id: str) -> dict:
    """Ask yt-dlp for metadata + best audio-only format. Cached in-process."""
    url = f"https://www.youtube.com/watch?v={video_id}"
    opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "format": "bestaudio[ext=m4a]/bestaudio/best",
        # The default web client now returns PO-token-gated URLs that 403
        # when fetched server-side; the android client yields directly
        # fetchable URLs.
        "extractor_args": {"youtube": {"player_client": ["android"]}},
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)
    return {
        "id": info["id"],
        "title": info.get("title"),
        "duration": info.get("duration"),
        "uploader": info.get("uploader"),
        "thumbnail": info.get("thumbnail"),
        "audio_url": info.get("url"),
    }


def resolve(video_id: str) -> dict:
    try:
        return _resolve_cached(video_id)
    except Exception as exc:  # noqa: BLE001 - surface any yt-dlp failure as 502
        raise HTTPException(status_code=502, detail=f"yt-dlp failed: {exc}") from exc


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


class LoginRequest(BaseModel):
    username: str
    password: str


@app.post("/api/login")
def login(body: LoginRequest) -> dict:
    """Exchange username/password for a JWT bearer token."""
    if not verify_credentials(body.username, body.password):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    return {"access_token": create_token(body.username), "token_type": "bearer"}


@app.get("/api/track/{video_id}")
def get_track(video_id: str, user: str = Depends(get_current_user)) -> dict:
    """Metadata + direct audio URL for a video."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        raise HTTPException(status_code=400, detail="invalid video id")
    return resolve(video_id)


@app.get("/api/resolve")
def resolve_url(url: str, user: str = Depends(get_current_user)) -> dict:
    video_id = extract_video_id(url)
    if not video_id:
        raise HTTPException(status_code=400, detail="could not extract video id")
    return resolve(video_id)


@app.get("/api/stream/{video_id}")
def stream(video_id: str, request: Request, user: str = Depends(get_current_user)):
    """Proxy the audio stream (avoids CORS + hotlink expirations).

    Uses yt-dlp's own urllib opener so the request carries the exact
    headers/cookies the extractor used — googlevideo 403s plain httpx
    requests (SABR / IP-lock). Forwards the browser's Range header.
    """
    return _stream_response(video_id, request)


@app.get("/internal/stream/{video_id}")
def stream_internal(video_id: str, request: Request):
    """Internal stream endpoint — no auth required.

    Only callable within the same GCP project (Cloud Run IAM restricts
    external access). Used by music_app_server to proxy audio.
    """
    return _stream_response(video_id, request)


def _stream_response(video_id: str, request: Request):
    """Shared stream logic for both authenticated and internal endpoints."""
    track = resolve(video_id)
    audio_url = track["audio_url"]

    range_header = request.headers.get("range")
    req = urllib.request.Request(audio_url)
    if range_header:
        req.add_header("Range", range_header)
    req.add_header("User-Agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64)")

    def iter_chunks():
        with yt_dlp.YoutubeDL().urlopen(req) as resp:
            while True:
                chunk = resp.read(64 * 1024)
                if not chunk:
                    break
                yield chunk

    return StreamingResponse(
        iter_chunks(),
        media_type="audio/mp4",
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/search")
async def search(
    query: str, user: str = Depends(get_current_user)
) -> dict:
    """Search YouTube via yt-dlp — returns {"videos": [...], "playlists": [...]}."""
    videos: list[dict] = []
    playlists: list[dict] = []

    def _search():
        # Videos: flat ytsearch.
        opts = {"quiet": True, "noplaylist": True, "extract_flat": True}
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(f"ytsearch10:{query}", download=False)
            for entry in info.get("entries", []):
                videos.append(
                    {
                        "id": entry.get("id"),
                        "title": entry.get("title"),
                        "uploader": entry.get("uploader"),
                        "duration": entry.get("duration"),
                        "thumbnail": entry.get("thumbnail"),
                    }
                )
        # Playlists: query the results page with the "playlists" filter
        # (sp=EgIQAw%3D%3D) and extract flat — entries are playlist stubs.
        popts = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": "in_playlist",
        }
        with yt_dlp.YoutubeDL(popts) as ydl:
            info = ydl.extract_info(
                "https://www.youtube.com/results?search_query="
                + urllib.parse.quote(query)
                + "&sp=EgIQAw%253D%253D",
                download=False,
            )
            for entry in info.get("entries", []):
                if entry.get("_type") not in (None, "playlist") and entry.get("ie_key") != "YoutubeTab":
                    continue
                playlists.append(
                    {
                        "id": entry.get("id"),
                        "title": entry.get("title"),
                        "uploader": entry.get("uploader") or entry.get("channel"),
                        "count": entry.get("playlist_count"),
                        "thumbnail": entry.get("thumbnails", [{}])[-1].get("url")
                        if entry.get("thumbnails")
                        else entry.get("thumbnail"),
                    }
                )

    await asyncio.to_thread(_search)
    return {"videos": videos, "playlists": playlists[:10]}


@app.get("/api/playlist/{playlist_id}")
async def get_playlist(playlist_id: str, user: str = Depends(get_current_user)) -> dict:
    """Fetch a YouTube playlist's tracks (flat — no per-video resolution)."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{12,60}", playlist_id):
        raise HTTPException(status_code=400, detail="invalid playlist id")
    tracks: list[dict] = []

    def _fetch():
        opts = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": "in_playlist",
            "extractor_args": {"youtube": {"player_client": ["android"]}},
        }
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(f"https://www.youtube.com/playlist?list={playlist_id}", download=False)
            for entry in info.get("entries", []):
                if not entry.get("id"):
                    continue
                tracks.append(
                    {
                        "id": entry.get("id"),
                        "title": entry.get("title"),
                        "uploader": entry.get("uploader") or entry.get("channel"),
                        "duration": entry.get("duration"),
                        "thumbnail": entry.get("thumbnail"),
                    }
                )

    await asyncio.to_thread(_fetch)
    return {"id": playlist_id, "title": None, "tracks": tracks}
