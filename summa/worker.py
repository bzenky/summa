import dataclasses
import threading

import httpx

from summa import youtube
from summa.config import Settings
from summa.store import Job, Store
from summa.summarize import new_client, summarize


def process(job: Job, store: Store, settings: Settings, client: httpx.Client) -> None:
    language = job.language or settings.language
    settings = dataclasses.replace(settings, language=language)
    try:
        store.set_progress(job.id, "Fetching video info")
        meta = youtube.fetch_metadata(job.video_id)
        store.set_metadata(job.id, meta)
        store.set_progress(job.id, "Fetching captions")
        segments = youtube.fetch_transcript(job.video_id)
        summary = summarize(
            segments, meta.title, settings, client, lambda label: store.set_progress(job.id, label)
        )
        store.finish(job.id, dataclasses.replace(summary, language=language), settings.model)
    except youtube.NoCaptions:
        store.mark_no_captions(job.id)
    except Exception as e:
        store.fail(job.id, str(e) or type(e).__name__)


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
