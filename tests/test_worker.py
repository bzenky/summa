import dataclasses

import pytest

from summa import worker
from summa.config import Settings
from summa.store import Status, Store
from summa.summarize import OllamaUnavailable, Summary, Topic
from summa.youtube import Metadata, NoCaptions, Segment

URL = "https://youtu.be/aaaaaaaaaaa"
EN = "English"


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "summa.db")


@pytest.fixture
def settings(tmp_path):
    return Settings(tmp_path / "summa.db", "http://ollama.test", "m:1", 16384, "English")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    monkeypatch.setattr(worker.youtube, "fetch_metadata", lambda vid: Metadata("A title", 61))


def claimed(store):
    store.enqueue(URL, EN)
    return store.claim_next()


def test_no_captions_ends_in_no_captions(store, settings, monkeypatch):
    def boom(vid):
        raise NoCaptions(vid)

    monkeypatch.setattr(worker.youtube, "fetch_transcript", boom)
    job = claimed(store)
    worker.process(job, store, settings, client=None)
    done = store.get(job.id)
    assert done.status is Status.NO_CAPTIONS
    assert done.title == "A title"


def test_success_stores_summary(store, settings, monkeypatch):
    summary = Summary([Topic("t", "e", "00:00")], "s")
    monkeypatch.setattr(worker.youtube, "fetch_transcript", lambda vid: [Segment(0, "hi")])
    monkeypatch.setattr(worker, "summarize", lambda *a, **k: summary)
    job = claimed(store)
    worker.process(job, store, settings, client=None)
    done = store.get(job.id)
    assert (done.status, done.model) == (Status.DONE, "m:1")
    assert done.summary == dataclasses.replace(summary, language="English")
    assert done.duration_s == 61


def test_other_errors_fail_the_job_with_message(store, settings, monkeypatch):
    def unavailable(*a, **k):
        raise OllamaUnavailable("Ollama not reachable at x")

    monkeypatch.setattr(worker.youtube, "fetch_transcript", lambda vid: [Segment(0, "hi")])
    monkeypatch.setattr(worker, "summarize", unavailable)
    job = claimed(store)
    worker.process(job, store, settings, client=None)
    done = store.get(job.id)
    assert done.status is Status.FAILED
    assert done.error == "Ollama not reachable at x"


def test_progress_is_written_in_order_and_cleared_on_finish(store, settings, monkeypatch):
    job = claimed(store)
    seen = []
    monkeypatch.setattr(worker.youtube, "fetch_transcript", lambda vid: [Segment(0, "hi")])

    def fake_summarize(segments, title, settings, client, on_progress):
        seen.append(store.get(job.id).progress)
        on_progress("Summarizing")
        seen.append(store.get(job.id).progress)
        return Summary([Topic("t", "e", "00:00")], "s")

    monkeypatch.setattr(worker, "summarize", fake_summarize)
    worker.process(job, store, settings, client=None)
    assert seen == ["Fetching captions", "Summarizing"]
    done = store.get(job.id)
    assert (done.status, done.progress) == (Status.DONE, None)


def test_progress_is_cleared_on_failure(store, settings, monkeypatch):
    job = claimed(store)
    monkeypatch.setattr(worker.youtube, "fetch_transcript", lambda vid: [Segment(0, "hi")])

    def boom(*a, **k):
        store.set_progress(job.id, "Summarizing")
        raise OllamaUnavailable("down")

    monkeypatch.setattr(worker, "summarize", boom)
    worker.process(job, store, settings, client=None)
    assert store.get(job.id).progress is None


@pytest.mark.parametrize("requested, used", [("Spanish", "Spanish"), (None, "English")])
def test_job_language_reaches_the_summarizer_and_is_stored(store, settings, monkeypatch, requested, used):
    seen = []

    def fake_summarize(segments, title, settings, client, on_progress):
        seen.append(settings.language)
        return Summary([Topic("t", "e", "00:00")], "s")

    monkeypatch.setattr(worker.youtube, "fetch_transcript", lambda vid: [Segment(0, "hi")])
    monkeypatch.setattr(worker, "summarize", fake_summarize)
    store.enqueue(URL, requested or EN)
    job = store.claim_next()
    job = dataclasses.replace(job, language=requested)
    worker.process(job, store, settings, client=None)
    assert seen == [used]
    assert store.get(job.id).summary.language == used
