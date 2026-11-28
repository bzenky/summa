import pytest

from summa.store import Status, Store
from summa.summarize import Summary, Topic

A = "https://youtu.be/aaaaaaaaaaa"
B = "https://youtu.be/bbbbbbbbbbb"
SUMMARY = Summary([Topic("t", "e", "00:05")], "s")


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "db" / "summa.db")


def test_enqueue_is_idempotent(store):
    first = store.enqueue(A)
    again = store.enqueue("https://www.youtube.com/watch?v=aaaaaaaaaaa")
    assert first.status is Status.QUEUED
    assert again.id == first.id
    assert len(store.list_jobs()) == 1


def test_enqueue_rejects_bad_url(store):
    with pytest.raises(ValueError):
        store.enqueue("nope")


def test_enqueue_keeps_finished_jobs_unchanged(store):
    job = store.enqueue(A)
    store.claim_next()
    store.finish(job.id, SUMMARY, "m")
    again = store.enqueue(A)
    assert again.status is Status.DONE
    assert again.summary == SUMMARY


def test_enqueue_keeps_no_captions(store):
    job = store.enqueue(A)
    store.claim_next()
    store.mark_no_captions(job.id)
    assert store.enqueue(A).status is Status.NO_CAPTIONS


def test_failed_job_requeues_and_clears_error(store):
    job = store.enqueue(A)
    store.claim_next()
    store.fail(job.id, "boom")
    assert store.get(job.id).error == "boom"
    again = store.enqueue(A)
    assert again.id == job.id
    assert again.status is Status.QUEUED
    assert again.error is None


def test_claim_next_is_fifo_and_empty_returns_none(store):
    assert store.claim_next() is None
    a, b = store.enqueue(A), store.enqueue(B)
    first, second = store.claim_next(), store.claim_next()
    assert (first.id, second.id) == (a.id, b.id)
    assert first.status is Status.RUNNING
    assert store.claim_next() is None


def test_recover_resets_running(store):
    job = store.enqueue(A)
    store.claim_next()
    store.recover()
    assert store.get(job.id).status is Status.QUEUED


def test_list_newest_first_and_delete(store):
    a, b = store.enqueue(A), store.enqueue(B)
    assert [j.id for j in store.list_jobs()] == [b.id, a.id]
    store.delete(a.id)
    assert store.get(a.id) is None


def test_claim_by_id_only_once(store):
    job = store.enqueue("https://youtu.be/jNQXAC9IVRw")
    assert store.claim(job.id).status is Status.RUNNING
    assert store.claim(job.id) is None
    assert store.claim_next() is None
