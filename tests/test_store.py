import sqlite3
from contextlib import closing

import pytest

from summa.progress import Progress, Step
from summa.config import Length
from summa.store import Source, Status, Store
from summa.summarize import Summary, Topic
from summa.youtube import Segment, Track, Transcript

A = "https://youtu.be/aaaaaaaaaaa"
B = "https://youtu.be/bbbbbbbbbbb"
EN, PT = "English", "Portuguese"
SUMMARY = Summary([Topic("t", "e", "00:05")], "s")


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "db" / "summa.db")


def test_enqueue_is_idempotent(store):
    first = store.enqueue(A, EN)
    again = store.enqueue("https://www.youtube.com/watch?v=aaaaaaaaaaa", EN)
    assert first.status is Status.QUEUED
    assert again.id == first.id
    assert len(store.list_jobs()) == 1


def test_enqueue_rejects_bad_url(store):
    with pytest.raises(ValueError):
        store.enqueue("nope", EN)


def test_enqueue_keeps_finished_jobs_unchanged(store):
    job = store.enqueue(A, EN)
    store.claim_next()
    store.finish(job.id, SUMMARY, "m")
    again = store.enqueue(A, EN)
    assert again.status is Status.DONE
    assert again.summary == SUMMARY


def test_enqueue_keeps_no_captions(store):
    job = store.enqueue(A, EN)
    store.claim_next()
    store.mark_no_captions(job.id)
    assert store.enqueue(A, EN).status is Status.NO_CAPTIONS


def test_failed_job_requeues_and_clears_error(store):
    job = store.enqueue(A, EN)
    store.claim_next()
    store.fail(job.id, "boom")
    assert store.get(job.id).error == "boom"
    again = store.enqueue(A, EN)
    assert again.id == job.id
    assert again.status is Status.QUEUED
    assert again.error is None


def test_claim_next_is_fifo_and_empty_returns_none(store):
    assert store.claim_next() is None
    a, b = store.enqueue(A, EN), store.enqueue(B, EN)
    first, second = store.claim_next(), store.claim_next()
    assert (first.id, second.id) == (a.id, b.id)
    assert first.status is Status.RUNNING
    assert store.claim_next() is None


def test_recover_resets_running(store):
    job = store.enqueue(A, EN)
    store.claim_next()
    store.recover()
    assert store.get(job.id).status is Status.QUEUED


def test_list_newest_first_and_delete(store):
    a, b = store.enqueue(A, EN), store.enqueue(B, EN)
    assert [j.id for j in store.list_jobs()] == [b.id, a.id]
    store.delete(a.id)
    assert store.get(a.id) is None


def test_claim_by_id_only_once(store):
    job = store.enqueue("https://youtu.be/jNQXAC9IVRw", EN)
    assert store.claim(job.id).status is Status.RUNNING
    assert store.claim(job.id) is None
    assert store.claim_next() is None


@pytest.mark.parametrize("end", ["finish", "no_captions", "fail"])
def test_requeue_keeps_summary_and_clears_error_and_progress(store, end):
    job = store.enqueue(A, EN)
    store.claim_next()
    store.finish(job.id, SUMMARY, "m")
    store.requeue(job.id)
    store.claim_next()
    store.set_progress(job.id, Progress(Step.SUMMARIZING))
    {
        "finish": lambda: store.finish(job.id, SUMMARY, "m"),
        "no_captions": lambda: store.mark_no_captions(job.id),
        "fail": lambda: store.fail(job.id, "boom"),
    }[end]()
    ended = store.get(job.id)
    assert ended.progress is None
    again = store.requeue(job.id)
    assert (again.status, again.error, again.progress) == (Status.QUEUED, None, None)
    assert again.summary == SUMMARY


def test_requeue_refuses_queued_running_and_unknown(store):
    job = store.enqueue(A, EN)
    assert store.requeue(job.id) is None
    store.claim_next()
    assert store.requeue(job.id) is None
    assert store.get(job.id).status is Status.RUNNING
    assert store.requeue(999) is None


def test_set_progress_only_applies_while_running(store):
    job = store.enqueue(A, EN)
    store.set_progress(job.id, Progress(Step.SUMMARIZING))
    assert store.get(job.id).progress is None
    store.claim_next()
    store.set_progress(job.id, Progress(Step.SUMMARIZING))
    assert store.get(job.id).progress == Progress(Step.SUMMARIZING)


def test_opening_a_database_from_before_progress_keeps_its_rows(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE jobs (id INTEGER PRIMARY KEY, video_id TEXT NOT NULL UNIQUE, "
        "url TEXT NOT NULL, title TEXT, duration_s INTEGER, status TEXT NOT NULL, "
        "error TEXT, result_json TEXT, model TEXT, created_at TEXT, updated_at TEXT)"
    )
    conn.execute(
        "INSERT INTO jobs(video_id, url, title, status, result_json, created_at, updated_at) "
        "VALUES('aaaaaaaaaaa', 'u', 'Old', 'done', ?, 'x', 'y')",
        (SUMMARY.to_json(),),
    )
    conn.commit()
    conn.close()
    store = Store(path)
    [job] = store.list_jobs()
    assert (job.title, job.summary, job.progress) == ("Old", SUMMARY, None)
    assert Store(path).requeue(job.id).status is Status.QUEUED


def finished(store, language=EN, end="finish"):
    job = store.enqueue(A, language)
    store.claim_next()
    if end == "finish":
        store.finish(job.id, SUMMARY, "m")
    elif end == "no_captions":
        store.mark_no_captions(job.id)
    else:
        store.fail(job.id, "boom")
    return job.id


def test_new_video_keeps_its_language(store):
    assert store.enqueue(A, PT).language == PT


def test_failed_video_requeues_with_the_new_language(store):
    job_id = finished(store, end="fail")
    again = store.enqueue(A, PT)
    assert (again.id, again.status, again.error, again.language) == (job_id, Status.QUEUED, None, PT)


def test_queued_video_takes_the_new_language_and_stays_queued(store):
    job = store.enqueue(A, EN)
    again = store.enqueue(A, PT)
    assert (again.id, again.status, again.language) == (job.id, Status.QUEUED, PT)


@pytest.mark.parametrize("end", ["finish", "no_captions"])
def test_finished_video_in_another_language_requeues_and_keeps_the_summary(store, end):
    job_id = finished(store, end=end)
    again = store.enqueue(A, PT)
    assert (again.id, again.status, again.language) == (job_id, Status.QUEUED, PT)
    assert (again.error, again.progress) == (None, None)
    assert again.summary == (SUMMARY if end == "finish" else None)


@pytest.mark.parametrize("end", ["finish", "no_captions"])
def test_finished_video_in_the_same_language_is_unchanged(store, end):
    finished(store, language=PT, end=end)
    before = store.get(1)
    assert store.enqueue(A, PT) == before


def test_running_video_is_unchanged_by_another_language(store):
    store.enqueue(A, EN)
    store.claim_next()
    again = store.enqueue(A, PT)
    assert (again.status, again.language) == (Status.RUNNING, EN)


def test_requeue_sets_language_when_given_and_keeps_it_otherwise(store):
    job_id = finished(store)
    assert store.requeue(job_id, PT).language == PT
    store.claim_next()
    store.finish(job_id, SUMMARY, "m")
    assert store.requeue(job_id).language == PT


def test_opening_a_database_from_before_language_adds_the_column(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE jobs (id INTEGER PRIMARY KEY, video_id TEXT NOT NULL UNIQUE, "
        "url TEXT NOT NULL, title TEXT, duration_s INTEGER, status TEXT NOT NULL, "
        "error TEXT, progress TEXT, result_json TEXT, model TEXT, created_at TEXT, updated_at TEXT)"
    )
    conn.execute(
        "INSERT INTO jobs(video_id, url, title, status, result_json, created_at, updated_at) "
        "VALUES('aaaaaaaaaaa', 'u', 'Old', 'done', ?, 'x', 'y')",
        (SUMMARY.to_json(),),
    )
    conn.commit()
    conn.close()
    [job] = Store(path).list_jobs()
    assert (job.title, job.summary, job.language, job.source) == ("Old", SUMMARY, None, Source.CAPTIONS)
    assert Store(path).enqueue(A, PT).status is Status.QUEUED


def test_summary_from_before_language_reads_with_none_language():
    raw = '{"topics": [{"title": "t", "explanation": "e", "start": "00:05"}], "summary": "s"}'
    assert Summary.from_json(raw) == SUMMARY


def test_requeue_with_audio_switches_the_source_and_later_requeues_keep_it(store):
    job = store.enqueue(A, EN)
    assert job.source is Source.CAPTIONS
    store.claim_next()
    store.mark_no_captions(job.id)
    assert store.requeue(job.id, source=Source.AUDIO).source is Source.AUDIO
    store.claim_next()
    store.finish(job.id, SUMMARY, "m")
    assert store.requeue(job.id, PT).source is Source.AUDIO


def test_saved_transcripts_read_back_per_source(store):
    job = store.enqueue(A, EN)
    assert store.transcript(job.id, Source.CAPTIONS) is None
    track = Track("pt-BR", False)
    captions = Transcript(
        Source.CAPTIONS, [Segment(0.0, "olá"), Segment(4.5, "mundo")], "pt-BR", track, (track,)
    )
    audio = Transcript(Source.AUDIO, [Segment(0.5, "olá mundo")], "pt")
    store.save_transcript(job.id, captions)
    store.save_transcript(job.id, audio)
    assert store.transcript(job.id, Source.CAPTIONS) == captions
    assert store.transcript(job.id, Source.AUDIO) == audio


def test_opening_an_old_database_keeps_its_whisper_transcripts(tmp_path):
    path = tmp_path / "old.db"
    Store(path)
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute(
            "INSERT INTO jobs(video_id, url, status, transcript_json) "
            "VALUES('aaaaaaaaaaa', 'u', 'done', ?)",
            ('[[0.0, "olá"], [4.5, "mundo"]]',),
        )
    store = Store(path)
    Store(path)
    job = store.list_jobs()[0]
    assert store.transcript(job.id, Source.AUDIO) == Transcript(
        Source.AUDIO, [Segment(0.0, "olá"), Segment(4.5, "mundo")], None
    )
    assert store.transcript(job.id, Source.CAPTIONS) is None


def test_enqueue_with_audio_sets_the_source(store):
    assert store.enqueue(A, EN, Source.AUDIO).source is Source.AUDIO


def test_resubmitting_a_finished_video_with_another_source_requeues_it(store):
    job = store.enqueue(A, EN)
    store.claim_next()
    store.finish(job.id, SUMMARY, "m")
    assert store.enqueue(A, EN).status is Status.DONE
    again = store.enqueue(A, EN, Source.AUDIO)
    assert (again.status, again.source, again.summary) == (Status.QUEUED, Source.AUDIO, SUMMARY)


def test_cancelling_a_queued_resummarize_restores_the_previous_summary(store):
    job = store.enqueue(A, EN)
    store.claim_next()
    english = Summary(SUMMARY.topics, "s", EN)
    store.finish(job.id, english, "m")
    store.requeue(job.id, PT, Source.AUDIO)
    cancelled = store.request_cancel(job.id)
    assert (cancelled.status, cancelled.summary, cancelled.error) == (Status.DONE, english, None)
    assert (cancelled.language, cancelled.source) == (EN, Source.CAPTIONS)


def test_cancelling_a_restored_summary_keeps_its_own_language_and_source(store):
    job = store.enqueue(A, EN, Source.AUDIO)
    store.claim_next()
    store.finish(job.id, Summary([], "s", EN, Source.AUDIO), "m")
    store.requeue(job.id, PT, Source.CAPTIONS)
    cancelled = store.request_cancel(job.id)
    assert (cancelled.language, cancelled.source) == (EN, Source.AUDIO)


def test_cancelling_a_queued_job_with_no_summary_fails_it(store):
    job = store.enqueue(A, EN)
    cancelled = store.request_cancel(job.id)
    assert (cancelled.status, cancelled.error) == (Status.FAILED, "Cancelled")
    assert store.requeue(job.id).status is Status.QUEUED


def test_cancelling_a_running_job_only_flags_it_until_the_worker_stops(store):
    job = store.enqueue(A, EN)
    store.claim_next()
    flagged = store.request_cancel(job.id)
    assert (flagged.status, flagged.cancel_requested) == (Status.RUNNING, True)
    assert store.cancel_requested(job.id)
    store.mark_cancelled(job.id)
    done = store.get(job.id)
    assert (done.status, done.error, done.cancel_requested) == (Status.FAILED, "Cancelled", False)


def test_only_queued_or_running_jobs_can_be_cancelled(store):
    job = store.enqueue(A, EN)
    store.claim_next()
    store.finish(job.id, SUMMARY, "m")
    assert store.request_cancel(job.id) is None
    assert store.request_cancel(999) is None


def test_restart_finishes_a_cancel_the_worker_never_saw(store):
    job = store.enqueue(A, EN)
    other = store.enqueue(B, EN)
    store.claim_next()
    store.claim_next()
    store.request_cancel(job.id)
    store.recover()
    assert store.get(job.id).status is Status.FAILED
    assert store.get(other.id).status is Status.QUEUED


def test_saved_parts_read_back_until_the_job_finishes(store):
    job = store.enqueue(A, EN)
    assert store.parts(job.id) == {}
    other = Summary([Topic("u", "f", None)], 'say "hi"')
    store.save_part(job.id, "k1", SUMMARY)
    store.save_part(job.id, "k2", other)
    store.claim_next()
    store.fail(job.id, "boom")
    assert store.parts(job.id) == {"k1": SUMMARY, "k2": other}
    store.requeue(job.id)
    store.claim_next()
    store.finish(job.id, SUMMARY, "m")
    assert store.parts(job.id) == {}


def test_resubmitting_a_finished_video_at_another_length_requeues_it(store):
    job = store.enqueue(A, EN)
    store.claim_next()
    store.finish(job.id, SUMMARY, "m")
    assert store.enqueue(A, EN, Source.CAPTIONS, Length.STANDARD).status is Status.DONE
    again = store.enqueue(A, EN, Source.CAPTIONS, Length.SHORT)
    assert (again.status, again.length, again.summary) == (Status.QUEUED, Length.SHORT, SUMMARY)


def test_requeue_sets_length_when_given_and_keeps_it_otherwise(store):
    job = store.enqueue(A, EN)
    store.fail(job.id, "boom")
    assert store.requeue(job.id, length=Length.DETAILED).length is Length.DETAILED
    store.fail(job.id, "boom")
    assert store.requeue(job.id, PT).length is Length.DETAILED


def test_cancelling_a_resummarize_restores_the_length_of_the_summary(store):
    job = store.enqueue(A, EN, Source.CAPTIONS, Length.SHORT)
    store.claim_next()
    store.finish(job.id, Summary([], "s", EN, length=Length.SHORT), "m")
    store.requeue(job.id, length=Length.DETAILED)
    assert store.request_cancel(job.id).length is Length.SHORT
