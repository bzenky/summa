import re
from http.cookiejar import MozillaCookieJar
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import requests

from youtube_transcript_api import (
    NoTranscriptFound,
    TranscriptsDisabled,
    YouTubeTranscriptApi,
)

_ID = re.compile(r"[A-Za-z0-9_-]{11}")
_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}
_PATH_PREFIXES = ("shorts", "embed", "live")


class Source(StrEnum):
    CAPTIONS = "captions"
    AUDIO = "audio"


class NoCaptions(Exception):
    pass


@dataclass(frozen=True)
class Segment:
    start: float
    text: str


@dataclass(frozen=True)
class Metadata:
    title: str | None
    duration_s: int | None


def parse_video_id(url_or_id: str) -> str:
    s = url_or_id.strip()
    if _ID.fullmatch(s):
        return s
    if "://" not in s:
        s = "https://" + s
    u = urlparse(s)
    host = (u.hostname or "").lower()
    parts = [p for p in u.path.split("/") if p]
    candidate = None
    if host == "youtu.be" and parts:
        candidate = parts[0]
    elif host in _HOSTS:
        if u.path == "/watch":
            candidate = parse_qs(u.query).get("v", [None])[0]
        elif len(parts) >= 2 and parts[0] in _PATH_PREFIXES:
            candidate = parts[1]
    if candidate and _ID.fullmatch(candidate):
        return candidate
    raise ValueError(f"Not a YouTube video URL or id: {url_or_id!r}")


def _session(cookies: Path | None) -> requests.Session | None:
    if cookies is None:
        return None
    jar = MozillaCookieJar(cookies)
    jar.load(ignore_discard=True, ignore_expires=True)
    session = requests.Session()
    session.cookies.update(jar)
    return session


def _ydl_opts(cookies: Path | None, **opts) -> dict:
    """yt-dlp options shared by every call: quiet, Node for YouTube's JS checks, and cookies."""
    base = {"quiet": True, "no_warnings": True, "js_runtimes": {"node": {}}}
    if cookies is not None:
        base["cookiefile"] = str(cookies)
    return base | opts


def fetch_transcript(video_id: str, cookies: Path | None = None) -> list[Segment]:
    api = YouTubeTranscriptApi(http_client=_session(cookies))
    try:
        transcripts = list(api.list(video_id))
        manual = [t for t in transcripts if not t.is_generated]
        generated = [t for t in transcripts if t.is_generated]
        chosen = (manual or generated or [None])[0]
        if chosen is None:
            raise NoCaptions(video_id)
        snippets = chosen.fetch().snippets
    except (TranscriptsDisabled, NoTranscriptFound) as e:
        raise NoCaptions(video_id) from e
    segments = [Segment(s.start, s.text) for s in snippets if s.text.strip()]
    if not segments:
        raise NoCaptions(video_id)
    return segments


def fetch_metadata(video_id: str, cookies: Path | None = None) -> Metadata:
    import yt_dlp

    opts = _ydl_opts(cookies, skip_download=True)
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=False)
        duration = info.get("duration")
        return Metadata(info.get("title"), int(duration) if duration is not None else None)
    except Exception:
        return Metadata(None, None)


def download_audio(video_id: str, directory: Path, cookies: Path | None = None) -> Path:
    import yt_dlp

    opts = _ydl_opts(cookies, format="bestaudio/best", outtmpl=str(directory / "%(id)s.%(ext)s"))
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}")
        return Path(ydl.prepare_filename(info))
