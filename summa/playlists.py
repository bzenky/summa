"""Queue the videos of a YouTube playlist, a capped number per paste."""
from dataclasses import dataclass
from pathlib import Path

from summa import youtube
from summa.config import Length
from summa.store import Status, Store
from summa.youtube import Source

# Videos queued per paste, so that one playlist cannot flood YouTube with requests.
# Pasting the link again queues the next ones, since queued videos are skipped.
CAP = 25


@dataclass(frozen=True)
class Queued:
    title: str | None
    queued: int
    # Videos of the playlist that summa already has, other than failed ones.
    skipped: int
    # Videos left for the next paste because of the cap.
    remaining: int


def queue(
    store: Store, url: str, language: str, source: Source, length: Length, cookies: Path | None
) -> Queued:
    list_id = youtube.parse_playlist_id(url)
    if list_id is None:
        raise ValueError(f"Not a YouTube playlist link: {url!r}")
    playlist = youtube.fetch_playlist(list_id, cookies)
    known = {j.video_id: j.status for j in store.list_jobs()}
    new = [v for v in dict.fromkeys(playlist.video_ids) if known.get(v, Status.FAILED) is Status.FAILED]
    for video_id in new[:CAP]:
        store.enqueue(f"https://www.youtube.com/watch?v={video_id}", language, source, length)
    return Queued(
        playlist.title,
        queued=min(len(new), CAP),
        skipped=len(set(playlist.video_ids)) - len(new),
        remaining=max(0, len(new) - CAP),
    )
