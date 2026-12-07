import json
import logging
import re
from http.cookiejar import MozillaCookieJar
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from enum import StrEnum
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import requests

from youtube_transcript_api import (
    NoTranscriptFound,
    RequestBlocked,
    TranscriptsDisabled,
    YouTubeTranscriptApi,
)

_ID = re.compile(r"[A-Za-z0-9_-]{11}")
_LIST_ID = re.compile(r"[A-Za-z0-9_-]{2,64}")
log = logging.getLogger(__name__)

_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}
_PATH_PREFIXES = ("shorts", "embed", "live")


class Source(StrEnum):
    CAPTIONS = "captions"
    AUDIO = "audio"


class NoCaptions(Exception):
    pass


class YouTubeBlocked(Exception):
    """YouTube refused to serve this machine until it proves it is not a bot."""

    def __init__(self, cookies: Path | None):
        if cookies is None:
            fix = "Set SUMMA_COOKIES to a cookies.txt file exported from your browser."
        else:
            fix = f"The cookies in {cookies} have probably expired: export them again."
        super().__init__(
            f"YouTube is blocking requests from this machine. {fix} "
            "See \"YouTube asks to sign in\" in the README."
        )


# yt-dlp has no exception type for this, only the text of YouTube's challenge.
_BOT_CHECK = "not a bot"


@dataclass(frozen=True)
class Segment:
    start: float
    text: str


@dataclass(frozen=True)
class Track:
    """A caption track: its language code and whether YouTube generated it."""

    language: str
    generated: bool


@dataclass(frozen=True)
class Transcript:
    source: Source
    segments: list[Segment]
    # The caption track's language code, or the language Whisper heard.
    language: str | None
    # Captions only: the track read, and every track the video offered when it was read.
    # choose_track over `tracks` says whether a new summary language needs another track.
    track: Track | None = None
    tracks: tuple[Track, ...] = ()

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def from_json(cls, raw: str) -> "Transcript":
        data = json.loads(raw)
        return cls(
            Source(data["source"]),
            [Segment(**s) for s in data["segments"]],
            data.get("language"),
            Track(**data["track"]) if data.get("track") else None,
            tuple(Track(**t) for t in data.get("tracks", ())),
        )


@dataclass(frozen=True)
class Chapter:
    start: float
    title: str


@dataclass(frozen=True)
class Metadata:
    title: str | None
    duration_s: int | None
    # None when the lookup failed; empty when the video has no chapters.
    chapters: tuple[Chapter, ...] | None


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


def parse_playlist_id(url: str) -> str | None:
    """The list id of a playlist page link, or None for anything else.

    A video link that also names a playlist (`watch?v=...&list=...`) is not a playlist
    link: it summarizes just that video.
    """
    s = url.strip()
    if "://" not in s:
        s = "https://" + s
    u = urlparse(s)
    if (u.hostname or "").lower() not in _HOSTS or u.path.rstrip("/") != "/playlist":
        return None
    list_id = parse_qs(u.query).get("list", [None])[0]
    return list_id if list_id and _LIST_ID.fullmatch(list_id) else None


@dataclass(frozen=True)
class Playlist:
    title: str | None
    video_ids: list[str]


# Entries YouTube still lists in a playlist but cannot play.
_UNAVAILABLE = {"[Private video]", "[Deleted video]"}
# Enough for any playlist worth summarizing, while bounding the pages fetched.
_PLAYLIST_LIMIT = 500


def fetch_playlist(list_id: str, cookies: Path | None = None) -> Playlist:
    """The playable videos of a playlist, in order, from one listing without opening each."""
    import yt_dlp

    opts = _ydl_opts(cookies, extract_flat="in_playlist", playlistend=_PLAYLIST_LIMIT)
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(
                f"https://www.youtube.com/playlist?list={list_id}", download=False
            )
    except yt_dlp.utils.DownloadError as e:
        if _BOT_CHECK in str(e):
            raise YouTubeBlocked(cookies) from e
        raise ValueError(f"Could not read the playlist: {e}") from e
    ids = [
        e["id"] for e in info.get("entries") or ()
        if e and _ID.fullmatch(e.get("id") or "") and e.get("title") not in _UNAVAILABLE
    ]
    return Playlist(info.get("title"), ids)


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


# Summary languages offered in the web UI, by the caption language code they match.
_CAPTION_CODES = {
    "English": "en",
    "Brazilian Portuguese": "pt",
    "European Portuguese": "pt",
    "Spanish": "es",
    "French": "fr",
    "German": "de",
    "Italian": "it",
    "Japanese": "ja",
    "Korean": "ko",
    "Simplified Chinese": "zh",
}


def choose_track(tracks: Sequence[Track], language: str | None) -> Track | None:
    """Pick the caption track to summarize, or None when there is none.

    A video can carry tracks for YouTube's dubbed audio, which are worse input than the
    speaker's own words but look the same. So a track in the summary language wins, since
    it needs no translation either; otherwise creator captions beat auto-generated ones.
    """
    code = _CAPTION_CODES.get(language or "")
    in_language = [t for t in tracks if t.language.split("-")[0] == code]
    for group in (in_language, tracks):
        ranked = sorted(group, key=lambda t: t.generated)
        if ranked:
            return ranked[0]
    return None


def fetch_transcript(
    video_id: str, cookies: Path | None = None, language: str | None = None
) -> Transcript:
    api = YouTubeTranscriptApi(http_client=_session(cookies))
    try:
        listed = list(api.list(video_id))
        tracks = tuple(Track(t.language_code, t.is_generated) for t in listed)
        chosen = choose_track(tracks, language)
        if chosen is None:
            raise NoCaptions(video_id)
        snippets = listed[tracks.index(chosen)].fetch().snippets
    except (TranscriptsDisabled, NoTranscriptFound) as e:
        raise NoCaptions(video_id) from e
    except RequestBlocked as e:
        raise YouTubeBlocked(cookies) from e
    segments = [Segment(s.start, s.text) for s in snippets if s.text.strip()]
    if not segments:
        raise NoCaptions(video_id)
    return Transcript(Source.CAPTIONS, segments, chosen.language, chosen, tracks)


def fetch_metadata(video_id: str, cookies: Path | None = None) -> Metadata:
    import yt_dlp

    opts = _ydl_opts(cookies, skip_download=True)
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=False)
        duration = info.get("duration")
        chapters = tuple(
            Chapter(float(c["start_time"]), str(c.get("title") or ""))
            for c in info.get("chapters") or ()
        )
        return Metadata(info.get("title"), int(duration) if duration is not None else None, chapters)
    except Exception as e:
        # The job can still be summarized without a title, but say why it is missing:
        # expired cookies and yt-dlp breakage both land here.
        log.warning("Could not fetch metadata for %s: %s", video_id, e)
        return Metadata(None, None, None)


def download_audio(video_id: str, directory: Path, cookies: Path | None = None) -> Path:
    import yt_dlp

    opts = _ydl_opts(cookies, format="bestaudio/best", outtmpl=str(directory / "%(id)s.%(ext)s"))
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}")
            return Path(ydl.prepare_filename(info))
    except yt_dlp.utils.DownloadError as e:
        if _BOT_CHECK in str(e):
            raise YouTubeBlocked(cookies) from e
        raise
