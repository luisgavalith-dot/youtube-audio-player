import { useState, useRef, useEffect } from "react";
import { apiFetch, getToken, logout } from "./api.js";
import Login from "./Login.jsx";
import "./App.css";

const API = "http://localhost:8000";

export default function App() {
  const [authed, setAuthed] = useState(Boolean(getToken()));
  const [query, setQuery] = useState("");
  const [results, setResults] = useState({ videos: [], playlists: [] });
  const [playlist, setPlaylist] = useState([]);
  const [current, setCurrent] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const audioRef = useRef(null);

  // Keep refs in sync so the audio listeners below never use stale state.
  const playlistRef = useRef(playlist);
  const currentRef = useRef(current);
  useEffect(() => {
    playlistRef.current = playlist;
  }, [playlist]);
  useEffect(() => {
    currentRef.current = current;
  }, [current]);

  // Auto-next: attach once, read queue state through refs so the handlers
  // never go stale. Also surfaces stream errors instead of failing silently.
  useEffect(() => {
    const audio = audioRef.current;
    if (!audio) return;
    const onEnded = () => {
      const list = playlistRef.current;
      const idx = list.findIndex((t) => t.id === currentRef.current?.id);
      if (idx >= 0 && idx < list.length - 1) play(list[idx + 1]);
    };
    const onError = () => {
      if (audio.src) setError("stream error — the track may be unavailable, try the next one");
    };
    audio.addEventListener("ended", onEnded);
    audio.addEventListener("error", onError);
    return () => {
      audio.removeEventListener("ended", onEnded);
      audio.removeEventListener("error", onError);
    };
  }, []);

  if (!authed) {
    return <Login onLoggedIn={() => setAuthed(true)} />;
  }

  // Resolve a pasted YouTube URL (or raw video id) into a track.
  async function resolveUrl(url) {
    setLoading(true);
    setError(null);
    try {
      const res = await apiFetch(`/api/resolve?url=${encodeURIComponent(url)}`);
      if (!res.ok) throw new Error((await res.json()).detail || "resolve failed");
      const track = await res.json();
      addToPlaylist(track);
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  async function search() {
    if (!query.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const res = await apiFetch(`/api/search?query=${encodeURIComponent(query)}`);
      if (!res.ok) throw new Error("search failed");
      const data = await res.json();
      setResults({ videos: data.videos || [], playlists: data.playlists || [] });
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  function addToPlaylist(track) {
    setPlaylist((prev) => {
      if (prev.some((t) => t.id === track.id)) return prev;
      return [...prev, track];
    });
    if (!current) play(track);
  }

  // Load a YouTube playlist's tracks into the queue and start playing.
  async function playPlaylist(pl) {
    setLoading(true);
    setError(null);
    try {
      const res = await apiFetch(`/api/playlist/${encodeURIComponent(pl.id)}`);
      if (!res.ok) throw new Error("playlist fetch failed");
      const data = await res.json();
      const tracks = data.tracks || [];
      if (tracks.length === 0) throw new Error("playlist is empty");
      setPlaylist(tracks);
      play(tracks[0]);
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  function play(track) {
    setCurrent(track);
    // Point the audio element straight at the proxied stream. The token
    // rides as a query param (audio elements can't send headers), and the
    // backend supports Range requests so seeking works.
    if (audioRef.current) {
      audioRef.current.src = `${API}/api/stream/${track.id}?token=${encodeURIComponent(getToken())}`;
      audioRef.current.play().catch((e) => setError(`playback blocked: ${e.message}`));
    }
  }

  function playNext() {
    const idx = playlist.findIndex((t) => t.id === current?.id);
    if (idx >= 0 && idx < playlist.length - 1) play(playlist[idx + 1]);
  }

  function playPrev() {
    const idx = playlist.findIndex((t) => t.id === current?.id);
    if (idx > 0) play(playlist[idx - 1]);
  }

  function removeFromPlaylist(id) {
    setPlaylist((prev) => prev.filter((t) => t.id !== id));
  }

  function fmtDuration(seconds) {
    if (!seconds) return "";
    const m = Math.floor(seconds / 60);
    const s = Math.floor(seconds % 60);
    return `${m}:${String(s).padStart(2, "0")}`;
  }

  return (
    <div className="app">
      <header className="topbar">
        <h1>🎵 YouTube Audio Player</h1>
        <button className="logout" onClick={() => { logout(); setAuthed(false); }}>
          Log out
        </button>
      </header>

      <form
        className="url-form"
        onSubmit={(e) => {
          e.preventDefault();
          resolveUrl(query);
        }}
      >
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Paste a YouTube URL or search…"
        />
        <button type="submit" disabled={loading}>Play URL</button>
        <button type="button" onClick={search} disabled={loading}>Search</button>
      </form>

      {error && <p className="error">{error}</p>}

      {current && (
        <div className="now-playing">
          <img src={current.thumbnail} alt="" width={120} />
          <div>
            <strong>{current.title}</strong>
            <p>{current.uploader}</p>
          </div>
        </div>
      )}
      <audio ref={audioRef} controls autoPlay />

      {results.videos.length > 0 && (
        <section>
          <h2>Videos</h2>
          <ul className="track-list">
            {results.videos.map((t) => (
              <li key={t.id}>
                <img src={t.thumbnail} alt="" width={64} />
                <span className="title">{t.title}</span>
                <span className="meta">{t.uploader} · {fmtDuration(t.duration)}</span>
                <button onClick={() => addToPlaylist(t)}>Add</button>
              </li>
            ))}
          </ul>
        </section>
      )}

      {results.playlists.length > 0 && (
        <section>
          <h2>Playlists</h2>
          <ul className="track-list">
            {results.playlists.map((p) => (
              <li key={p.id}>
                <img src={p.thumbnail} alt="" width={64} />
                <span className="title">{p.title}</span>
                <span className="meta">{p.uploader}{p.count ? ` · ${p.count} tracks` : ""}</span>
                <button onClick={() => playPlaylist(p)}>▶ Play all</button>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section>
        <h2>Playlist ({playlist.length})</h2>
        <ul className="track-list">
          {playlist.map((t) => (
            <li key={t.id} className={current?.id === t.id ? "active" : ""}>
              <img src={t.thumbnail} alt="" width={64} />
              <span className="title">{t.title}</span>
              <span className="meta">{fmtDuration(t.duration)}</span>
              <button onClick={() => play(t)}>▶</button>
              <button onClick={() => removeFromPlaylist(t.id)}>✕</button>
            </li>
          ))}
          {playlist.length === 0 && <li className="empty">Nothing queued yet.</li>}
        </ul>
      </section>
    </div>
  );
}
