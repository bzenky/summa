import pytest

from summa import worker
from summa.config import Settings
from summa.store import Status, Store
from summa.summarize import OllamaUnavailable, Summary, Topic
from summa.youtube import Metadata, NoCaptions, Segment

URL = "https://youtu.be/aaaaaaaaaaa"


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
    store.enqueue(URL)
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
    monkeypatch.setattr(worker, "summarize", lambda *a: summary)
    job = claimed(store)
    worker.process(job, store, settings, client=None)
    done = store.get(job.id)
    assert (done.status, done.summary, done.model) == (Status.DONE, summary, "m:1")
    assert done.duration_s == 61


def test_other_errors_fail_the_job_with_message(store, settings, monkeypatch):
    def unavailable(*a):
        raise OllamaUnavailable("Ollama not reachable at x")

    monkeypatch.setattr(worker.youtube, "fetch_transcript", lambda vid: [Segment(0, "hi")])
    monkeypatch.setattr(worker, "summarize", unavailable)
    job = claimed(store)
    worker.process(job, store, settings, client=None)
    done = store.get(job.id)
    assert done.status is Status.FAILED
    assert done.error == "Ollama not reachable at x"
