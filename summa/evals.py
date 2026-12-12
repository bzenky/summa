"""Score summaries of the videos already in the database, to compare changes.

Transcripts are read from the local database and results are written next to it, so no
video content ever leaves this machine or enters the repository.
"""
import dataclasses
import json
import subprocess
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

import httpx

from summa import youtube
from summa.config import Settings
from summa.progress import Progress, Step
from summa.store import Job, Store
from summa.summarize import Summary, _seconds, summarize
from summa.youtube import Chapter, Source, Transcript

# A topic a little before a chapter's start still counts for it: topic times land on the
# 30-second block that holds them, which can begin before the chapter does.
CHAPTER_SLACK_S = 15
# Chapters shorter than this are too short to expect a topic of their own.
MIN_CHAPTER_S = 60
# A fixed seed makes Ollama answer the same input the same way, so a difference between two
# runs comes from what changed, not from sampling.
SEED = 42


@dataclass(frozen=True)
class Score:
    seconds: float
    parts: int
    topics: int
    # Words in the summary paragraphs and in all topic explanations.
    words: int
    snaps: int
    largest_gap_s: float
    # None when the video has no chapters long enough to score.
    chapters_covered: int | None
    chapters_total: int | None


@dataclass(frozen=True)
class VideoResult:
    video_id: str
    title: str | None
    score: Score
    summary: Summary


def largest_gap(summary: Summary, end_s: float) -> float:
    """The longest stretch of the video, from 0 to `end_s`, where no topic starts."""
    starts = sorted(_seconds(t.start) for t in summary.topics if t.start)
    edges = [0.0, *(s for s in starts if s <= end_s), end_s]
    return max(b - a for a, b in zip(edges, edges[1:]))


def chapter_coverage(
    summary: Summary, chapters: Sequence[Chapter], end_s: float
) -> tuple[int, int] | None:
    """How many of the chapters long enough to score have a topic starting in them."""
    starts = [_seconds(t.start) for t in summary.topics if t.start]
    ordered = sorted(chapters, key=lambda c: c.start)
    ends = [c.start for c in ordered[1:]] + [end_s]
    scored = [(c.start, end) for c, end in zip(ordered, ends) if end - c.start >= MIN_CHAPTER_S]
    if not scored:
        return None
    covered = sum(
        any(start - CHAPTER_SLACK_S <= s < end - CHAPTER_SLACK_S for s in starts)
        for start, end in scored
    )
    return covered, len(scored)


def _transcript(store: Store, job: Job) -> Transcript | None:
    other = Source.AUDIO if job.source is Source.CAPTIONS else Source.CAPTIONS
    return store.transcript(job.id, job.source) or store.transcript(job.id, other)


def _chapters(store: Store, job: Job, settings: Settings) -> tuple[Chapter, ...]:
    """The job's chapters, looked up once and saved when a job from before chapters lacks them."""
    if job.chapters is not None:
        return job.chapters
    meta = youtube.fetch_metadata(job.video_id, settings.cookies)
    store.set_metadata(job.id, meta)
    return meta.chapters or ()


def evaluate(
    job: Job, transcript: Transcript, chapters: Sequence[Chapter], settings: Settings,
    client: httpx.Client, split_on_chapters: bool = True,
) -> VideoResult:
    parts, snaps = 1, 0

    def on_progress(update: Progress) -> None:
        nonlocal parts
        if update.step is Step.SUMMARIZING and update.total:
            parts = update.total

    def on_snap(moved: int) -> None:
        nonlocal snaps
        snaps += moved

    started = time.monotonic()
    summary = summarize(
        transcript.segments, job.title, settings, client, on_progress,
        chapters=chapters if split_on_chapters else (), on_snap=on_snap,
    )
    seconds = time.monotonic() - started
    end_s = float(job.duration_s or transcript.segments[-1].start)
    coverage = chapter_coverage(summary, chapters, end_s)
    score = Score(
        seconds=round(seconds, 1),
        parts=parts,
        topics=len(summary.topics),
        words=len(summary.summary.split()) + sum(len(t.explanation.split()) for t in summary.topics),
        snaps=snaps,
        largest_gap_s=largest_gap(summary, end_s),
        chapters_covered=coverage[0] if coverage else None,
        chapters_total=coverage[1] if coverage else None,
    )
    return VideoResult(job.video_id, job.title, score, summary)


def run(
    store: Store, settings: Settings, client: httpx.Client, video_ids: Sequence[str] = (),
    split_on_chapters: bool = True, on_result: Callable[[VideoResult], None] = lambda r: None,
) -> list[VideoResult]:
    """Summarize every saved transcript (or those of `video_ids`) and score each summary."""
    settings = dataclasses.replace(settings, seed=SEED)
    jobs = [j for j in reversed(store.list_jobs()) if not video_ids or j.video_id in video_ids]
    results = []
    for job in jobs:
        transcript = _transcript(store, job)
        if transcript is None or not transcript.segments:
            continue
        chapters = _chapters(store, job, settings)
        result = evaluate(job, transcript, chapters, settings, client, split_on_chapters)
        on_result(result)
        results.append(result)
    return results


def _commit() -> str | None:
    try:
        out = subprocess.run(
            ["git", "describe", "--always", "--dirty"], capture_output=True, text=True,
            cwd=Path(__file__).parent, check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return out.stdout.strip() or None


def save(results: Sequence[VideoResult], settings: Settings, label: str, directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d-%H%M%S")
    path = directory / f"{stamp}-{label}.json" if label else directory / f"{stamp}.json"
    data = {
        "label": label,
        "commit": _commit(),
        "model": settings.model,
        "num_ctx": settings.num_ctx,
        "length": settings.length,
        "videos": [
            {
                "video_id": r.video_id, "title": r.title, "score": asdict(r.score),
                "summary": json.loads(r.summary.to_json()),
            }
            for r in results
        ],
    }
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    return path


def load(path: Path) -> dict:
    return json.loads(path.read_text())


def find(name: str, directory: Path) -> Path:
    """A run by its path, or by part of its file name (such as its label) in `directory`.

    The newest match wins, since file names start with the time of the run.
    """
    path = Path(name).expanduser()
    if path.is_file():
        return path
    matches = sorted(directory.glob(f"*{name}*.json")) if directory.is_dir() else []
    if not matches:
        raise ValueError(f"No eval run matches {name!r} in {directory}")
    return matches[-1]


def _duration(seconds: float) -> str:
    m, s = divmod(int(round(seconds)), 60)
    return f"{m}m{s:02d}s"


def cells(score: dict) -> list[str]:
    chapters = (
        f"{score['chapters_covered']}/{score['chapters_total']}"
        if score["chapters_total"] else "-"
    )
    return [
        _duration(score["seconds"]), str(score["parts"]), str(score["topics"]),
        str(score.get("words", "-")), str(score["snaps"]), _duration(score["largest_gap_s"]), chapters,
    ]


HEADERS = ["time", "parts", "topics", "words", "snaps", "gap", "chapters"]


def table(rows: Sequence[tuple[str, list[str]]]) -> str:
    """Rows of (video title, cells), aligned under HEADERS."""
    names = [name[:40] for name, _ in rows]
    width = max([len("video"), *map(len, names)])
    widths = [max([len(h), *(len(c[i]) for _, c in rows)]) for i, h in enumerate(HEADERS)]
    lines = ["  ".join(["video".ljust(width), *(h.rjust(w) for h, w in zip(HEADERS, widths))])]
    for name, row in zip(names, rows):
        lines.append("  ".join([name.ljust(width), *(c.rjust(w) for c, w in zip(row[1], widths))]))
    return "\n".join(lines)


def compare(a: dict, b: dict) -> str:
    """The videos both runs scored, each cell as `before → after`."""
    before = {v["video_id"]: v for v in a["videos"]}
    rows = []
    for video in b["videos"]:
        if (old := before.get(video["video_id"])) is None:
            continue
        rows.append((
            video["title"] or video["video_id"],
            [x if x == y else f"{x} → {y}" for x, y in zip(cells(old["score"]), cells(video["score"]))],
        ))
    if not rows:
        raise ValueError("The two runs have no video in common")
    return table(rows)
