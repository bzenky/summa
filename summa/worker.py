import dataclasses
import threading

import httpx

from summa import youtube
from summa.config import Settings
from summa.progress import OnProgress, Progress, Step
from summa.store import Job, Source, Store, Task
from summa.summarize import new_client, summarize, translate
from summa.transcribe import transcribe_audio


class Cancelled(Exception):
    pass


def process(job: Job, store: Store, settings: Settings, client: httpx.Client) -> None:
    language = job.language or settings.language
    settings = dataclasses.replace(settings, language=language, length=job.length)

    def progress(update: Progress) -> None:
        if store.cancel_requested(job.id):
            raise Cancelled
        store.set_progress(job.id, update)

    try:
        if job.task is Task.TRANSLATE and job.summary:
            progress(Progress(Step.TRANSLATING))
            summary = translate(job.summary, language, settings, client)
            if store.cancel_requested(job.id):
                raise Cancelled
            store.finish(job.id, summary, job.model or settings.model)
            return
        title = job.title
        chapters = job.chapters
        if title is None or job.duration_s is None or chapters is None:
            progress(Progress(Step.FETCHING_INFO))
            meta = youtube.fetch_metadata(job.video_id, settings.cookies)
            store.set_metadata(job.id, meta)
            title = meta.title or title
            chapters = meta.chapters if meta.chapters is not None else chapters
        transcript = load_transcript(job, store, settings, progress)
        summary = summarize(
            transcript.segments, title, settings, client, progress,
            chapters=chapters or (),
            saved_parts=store.parts(job.id),
            on_part=lambda key, part: store.save_part(job.id, key, part),
        )
        if store.cancel_requested(job.id):
            raise Cancelled
        summary = dataclasses.replace(
            summary, language=language, source=job.source, video_language=transcript.language,
            length=job.length,
        )
        store.finish(job.id, summary, settings.model)
    except Cancelled:
        store.mark_cancelled(job.id)
    except youtube.NoCaptions:
        store.mark_no_captions(job.id)
    except Exception as e:
        store.fail(job.id, str(e) or type(e).__name__)


def load_transcript(
    job: Job, store: Store, settings: Settings, progress: OnProgress
) -> youtube.Transcript:
    saved = store.transcript(job.id, job.source)
    if job.source is Source.AUDIO:
        if saved:
            return saved
        transcript = transcribe_audio(job.video_id, settings.whisper_model, progress, settings.cookies)
    else:
        # Reuse the saved captions unless the new summary language picks another track.
        if saved and youtube.choose_track(saved.tracks, settings.language) == saved.track:
            return saved
        progress(Progress(Step.FETCHING_CAPTIONS))
        transcript = youtube.fetch_transcript(job.video_id, settings.cookies, settings.language)
    store.save_transcript(job.id, transcript)
    return transcript


class Worker:
    def __init__(self, store: Store, settings: Settings):
        self.store = store
        self.settings = settings
        self._wake = threading.Event()
        self._stopping = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True, name="summa-worker")

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stopping.set()
        self._wake.set()

    def wake(self) -> None:
        self._wake.set()

    def _run(self) -> None:
        with new_client() as client:
            while not self._stopping.is_set():
                job = self.store.claim_next()
                if job is None:
                    self._wake.wait(2)
                    self._wake.clear()
                    continue
                process(job, self.store, self.settings, client)
