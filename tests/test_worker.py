import dataclasses

import pytest

from summa import worker
from summa.config import Length, Settings
from summa.progress import Progress, Step
from summa.store import Source, Status, Store, Task
from summa.summarize import OllamaUnavailable, Summary, Topic
from summa.youtube import Chapter, Metadata, NoCaptions, Segment, Track, Transcript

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
    monkeypatch.setattr(worker.youtube, "fetch_metadata", lambda vid, *_: Metadata("A title", 61, ()))


EN_AUTO, PT_AUTO = Track("en", True), Track("pt", True)


def captions(*segments, track=EN_AUTO, tracks=(EN_AUTO,)):
    return Transcript(Source.CAPTIONS, list(segments), track.language, track, tracks)


def spoken(*segments, language="pt"):
    return Transcript(Source.AUDIO, list(segments), language)


def claimed(store):
    store.enqueue(URL, EN)
    return store.claim_next()


def test_no_captions_ends_in_no_captions(store, settings, monkeypatch):
    def boom(vid, *_):
        raise NoCaptions(vid)

    monkeypatch.setattr(worker.youtube, "fetch_transcript", boom)
    job = claimed(store)
    worker.process(job, store, settings, client=None)
    done = store.get(job.id)
    assert done.status is Status.NO_CAPTIONS
    assert done.title == "A title"


def test_success_stores_summary(store, settings, monkeypatch):
    summary = Summary([Topic("t", "e", "00:00")], "s")
    monkeypatch.setattr(worker.youtube, "fetch_transcript", lambda vid, *_: captions(Segment(0, "hi")))
    monkeypatch.setattr(worker, "summarize", lambda *a, **k: summary)
    job = claimed(store)
    worker.process(job, store, settings, client=None)
    done = store.get(job.id)
    assert (done.status, done.model) == (Status.DONE, "m:1")
    assert done.summary == dataclasses.replace(summary, language="English", video_language="en")
    assert done.duration_s == 61


def test_other_errors_fail_the_job_with_message(store, settings, monkeypatch):
    def unavailable(*a, **k):
        raise OllamaUnavailable("Ollama not reachable at x")

    monkeypatch.setattr(worker.youtube, "fetch_transcript", lambda vid, *_: captions(Segment(0, "hi")))
    monkeypatch.setattr(worker, "summarize", unavailable)
    job = claimed(store)
    worker.process(job, store, settings, client=None)
    done = store.get(job.id)
    assert done.status is Status.FAILED
    assert done.error == "Ollama not reachable at x"


def test_progress_is_written_in_order_and_cleared_on_finish(store, settings, monkeypatch):
    job = claimed(store)
    seen = []
    monkeypatch.setattr(worker.youtube, "fetch_transcript", lambda vid, *_: captions(Segment(0, "hi")))

    def fake_summarize(segments, title, settings, client, on_progress, **_):
        seen.append(store.get(job.id).progress)
        on_progress(Progress(Step.SUMMARIZING))
        seen.append(store.get(job.id).progress)
        return Summary([Topic("t", "e", "00:00")], "s")

    monkeypatch.setattr(worker, "summarize", fake_summarize)
    worker.process(job, store, settings, client=None)
    assert seen == [Progress(Step.FETCHING_CAPTIONS), Progress(Step.SUMMARIZING)]
    done = store.get(job.id)
    assert (done.status, done.progress) == (Status.DONE, None)


def test_progress_is_cleared_on_failure(store, settings, monkeypatch):
    job = claimed(store)
    monkeypatch.setattr(worker.youtube, "fetch_transcript", lambda vid, *_: captions(Segment(0, "hi")))

    def boom(*a, **k):
        store.set_progress(job.id, Progress(Step.SUMMARIZING))
        raise OllamaUnavailable("down")

    monkeypatch.setattr(worker, "summarize", boom)
    worker.process(job, store, settings, client=None)
    assert store.get(job.id).progress is None


@pytest.mark.parametrize("requested, used", [("Spanish", "Spanish"), (None, "English")])
def test_job_language_reaches_the_summarizer_and_is_stored(store, settings, monkeypatch, requested, used):
    seen = []

    def fake_summarize(segments, title, settings, client, on_progress, **_):
        seen.append(settings.language)
        return Summary([Topic("t", "e", "00:00")], "s")

    monkeypatch.setattr(worker.youtube, "fetch_transcript", lambda vid, *_: captions(Segment(0, "hi")))
    monkeypatch.setattr(worker, "summarize", fake_summarize)
    store.enqueue(URL, requested or EN)
    job = store.claim_next()
    job = dataclasses.replace(job, language=requested)
    worker.process(job, store, settings, client=None)
    assert seen == [used]
    assert store.get(job.id).summary.language == used


def audio_job(store):
    job = claimed(store)
    store.mark_no_captions(job.id)
    store.requeue(job.id, source=Source.AUDIO)
    return store.claim_next()


def test_audio_job_transcribes_instead_of_fetching_captions(store, settings, monkeypatch):
    calls = []

    def fake_transcribe(vid, model, on_progress, *_):
        calls.append((vid, model))
        on_progress(Progress(Step.TRANSCRIBING, 50, 100))
        return spoken(Segment(0, "spoken"))

    def no_captions(vid, *_):
        raise AssertionError("captions must not be fetched for an audio job")

    seen = []
    monkeypatch.setattr(worker.youtube, "fetch_transcript", no_captions)
    monkeypatch.setattr(worker, "transcribe_audio", fake_transcribe)
    monkeypatch.setattr(
        worker, "summarize", lambda segs, *a, **k: seen.append(segs) or Summary([], "s")
    )
    job = audio_job(store)
    worker.process(job, store, settings, client=None)
    assert calls == [("aaaaaaaaaaa", "small")]
    assert seen == [[Segment(0, "spoken")]]
    assert store.get(job.id).status is Status.DONE


def test_resummarizing_an_audio_job_reuses_the_saved_transcript(store, settings, monkeypatch):
    calls = []
    monkeypatch.setattr(
        worker, "transcribe_audio", lambda *a: calls.append(a) or spoken(Segment(0, "spoken"))
    )
    monkeypatch.setattr(worker, "summarize", lambda *a, **k: Summary([], "s"))
    job = audio_job(store)
    worker.process(job, store, settings, client=None)
    store.requeue(job.id, "Spanish")
    worker.process(store.claim_next(), store, settings, client=None)
    assert len(calls) == 1
    assert store.get(job.id).status is Status.DONE


def test_audio_with_no_speech_ends_in_no_captions(store, settings, monkeypatch):
    def silent(vid, model, on_progress, *_):
        raise NoCaptions(vid)

    monkeypatch.setattr(worker, "transcribe_audio", silent)
    job = audio_job(store)
    worker.process(job, store, settings, client=None)
    done = store.get(job.id)
    assert (done.status, done.source) == (Status.NO_CAPTIONS, Source.AUDIO)


def test_cancel_during_summarizing_keeps_the_previous_summary(store, settings, monkeypatch):
    old = Summary([Topic("old", "e", "00:00")], "old", "English")
    job = claimed(store)
    store.finish(job.id, old, "m:0")
    store.requeue(job.id, "Spanish")
    job = store.claim_next()

    def summarize_then_get_cancelled(segments, title, settings, client, on_progress, **_):
        store.request_cancel(job.id)
        on_progress(Progress(Step.SUMMARIZING, 2, 3))
        raise AssertionError("progress must stop a cancelled job")

    monkeypatch.setattr(worker.youtube, "fetch_transcript", lambda vid, *_: captions(Segment(0, "hi")))
    monkeypatch.setattr(worker, "summarize", summarize_then_get_cancelled)
    worker.process(job, store, settings, client=None)
    done = store.get(job.id)
    assert (done.status, done.summary, done.model, done.language) == (Status.DONE, old, "m:0", "English")


def test_cancel_during_the_last_call_discards_its_result(store, settings, monkeypatch):
    job = claimed(store)

    def finishes_after_cancel(*a, **k):
        store.request_cancel(job.id)
        return Summary([], "new")

    monkeypatch.setattr(worker.youtube, "fetch_transcript", lambda vid, *_: captions(Segment(0, "hi")))
    monkeypatch.setattr(worker, "summarize", finishes_after_cancel)
    worker.process(job, store, settings, client=None)
    done = store.get(job.id)
    assert (done.status, done.error, done.summary) == (Status.FAILED, "Cancelled", None)


def test_cancel_during_transcription_saves_no_transcript(store, settings, monkeypatch):
    job = audio_job(store)

    def transcribing(vid, model, on_progress):
        store.request_cancel(job.id)
        on_progress(Progress(Step.TRANSCRIBING, 40, 100))
        raise AssertionError("progress must stop a cancelled job")

    monkeypatch.setattr(worker, "transcribe_audio", transcribing)
    worker.process(job, store, settings, client=None)
    assert store.get(job.id).status is Status.FAILED
    assert store.transcript(job.id, Source.AUDIO) is None


def test_finished_summary_records_the_job_source(store, settings, monkeypatch):
    monkeypatch.setattr(worker, "transcribe_audio", lambda *a: spoken(Segment(0, "spoken")))
    monkeypatch.setattr(worker, "summarize", lambda *a, **k: Summary([], "s"))
    job = audio_job(store)
    worker.process(job, store, settings, client=None)
    assert store.get(job.id).summary.source is Source.AUDIO


def test_translate_task_translates_without_fetching_or_summarizing(store, settings, monkeypatch):
    original = Summary([Topic("Olá", "e", "00:05")], "s", "Português (Brasil)")
    job = claimed(store)
    store.finish(job.id, original, "old:7b")

    def forbidden(*a, **k):
        raise AssertionError("translate must not refetch or resummarize")

    monkeypatch.setattr(worker.youtube, "fetch_metadata", forbidden)
    monkeypatch.setattr(worker, "summarize", forbidden)
    monkeypatch.setattr(
        worker, "translate",
        lambda s, lang, *a: dataclasses.replace(s, topics=[Topic("Hello", "e", "00:05")], language=lang),
    )
    store.requeue(job.id, "English", task=Task.TRANSLATE)
    worker.process(store.claim_next(), store, settings, client=None)
    done = store.get(job.id)
    assert (done.status, done.language, done.model) == (Status.DONE, "English", "old:7b")
    assert done.summary.topics == [Topic("Hello", "e", "00:05")]


def test_a_new_summarize_request_resets_a_translate_task(store):
    job = claimed(store)
    store.finish(job.id, Summary([Topic("t", "e", "00:00")], "s", "English"), "m")
    store.requeue(job.id, "French", task=Task.TRANSLATE)
    store.claim_next()
    store.fail(job.id, "boom")
    assert store.requeue(job.id).task is Task.SUMMARIZE


def test_retry_after_a_failed_merge_reuses_the_parts_already_summarized(store, settings, monkeypatch):
    import json

    import httpx

    calls = []

    def handler(request):
        prompt = json.loads(request.content)["messages"][-1]["content"]
        merge = "consecutive parts of one video" in prompt
        calls.append("merge" if merge else "part")
        if merge and calls.count("merge") == 1:
            return httpx.Response(500, text="out of memory")
        topics = [] if merge else [{"title": "T", "explanation": "E", "start": "00:00"}]
        return httpx.Response(200, json={"message": {"content": json.dumps({"topics": topics, "summary": ["S."]})}})

    segments = [Segment(i * 40, "word " * 200) for i in range(20)]
    monkeypatch.setattr(worker.youtube, "fetch_transcript", lambda vid, *_: captions(*segments))
    client = httpx.Client(transport=httpx.MockTransport(handler))

    worker.process(claimed(store), store, settings, client)
    job = store.list_jobs()[0]
    assert job.status is Status.FAILED
    first_parts = calls.count("part")
    assert first_parts > 1 and len(store.parts(job.id)) == first_parts

    worker.process(store.requeue(job.id), store, settings, client)
    assert store.get(job.id).status is Status.DONE
    assert calls.count("part") == first_parts
    assert calls[-1] == "merge"
    assert store.parts(job.id) == {}


def test_failed_metadata_lookup_keeps_the_title_already_stored(store, settings, monkeypatch):
    monkeypatch.setattr(worker.youtube, "fetch_transcript", lambda vid, *_: captions(Segment(0, "hi")))
    monkeypatch.setattr(worker, "summarize", lambda *a, **k: Summary([], "s"))
    job = claimed(store)
    worker.process(job, store, settings, client=None)
    monkeypatch.setattr(worker.youtube, "fetch_metadata", lambda vid, *_: Metadata(None, None, None))
    worker.process(store.requeue(job.id), store, settings, client=None)
    done = store.get(job.id)
    assert (done.title, done.duration_s) == ("A title", 61)


def test_cookies_setting_reaches_every_youtube_call(store, settings, monkeypatch, tmp_path):
    cookies = tmp_path / "cookies.txt"
    settings = dataclasses.replace(settings, cookies=cookies)
    seen, langs = [], []
    monkeypatch.setattr(worker.youtube, "fetch_metadata", lambda vid, c: seen.append(c) or Metadata("t", 1, ()))
    monkeypatch.setattr(
        worker.youtube, "fetch_transcript", lambda vid, c, lang: seen.append(c) or langs.append(lang) or captions(Segment(0, "hi"))
    )
    monkeypatch.setattr(worker, "transcribe_audio", lambda vid, m, p, c: seen.append(c) or spoken(Segment(0, "x")))
    monkeypatch.setattr(worker, "summarize", lambda *a, **k: Summary([], "s"))
    worker.process(claimed(store), store, settings, client=None)
    job = store.requeue(store.list_jobs()[0].id, source=Source.AUDIO)
    worker.process(store.claim_next(), store, settings, client=None)
    assert seen == [cookies] * 3
    assert langs == [EN]


def fetches_counted(monkeypatch, *transcripts):
    calls = []

    def fetch(vid, cookies, language):
        calls.append(language)
        return transcripts[len(calls) - 1]

    monkeypatch.setattr(worker.youtube, "fetch_transcript", fetch)
    monkeypatch.setattr(worker, "summarize", lambda *a, **k: Summary([], "s"))
    return calls


def resummarize(store, settings, job_id, language):
    store.requeue(job_id, language)
    worker.process(store.claim_next(), store, settings, client=None)
    return store.get(job_id)


def test_resummarizing_captions_reuses_them_when_the_same_track_still_fits(store, settings, monkeypatch):
    calls = fetches_counted(monkeypatch, captions(Segment(0, "hi")))
    job = claimed(store)
    worker.process(job, store, settings, client=None)
    done = resummarize(store, settings, job.id, "Spanish")
    assert calls == [EN]
    assert (done.status, done.summary.video_language) == (Status.DONE, "en")


def test_resummarizing_in_a_language_with_its_own_track_fetches_that_track(store, settings, monkeypatch):
    tracks = (EN_AUTO, PT_AUTO)
    calls = fetches_counted(
        monkeypatch,
        captions(Segment(0, "hi"), tracks=tracks),
        captions(Segment(0, "oi"), track=PT_AUTO, tracks=tracks),
    )
    job = claimed(store)
    worker.process(job, store, settings, client=None)
    done = resummarize(store, settings, job.id, "Brazilian Portuguese")
    assert calls == [EN, "Brazilian Portuguese"]
    assert done.summary.video_language == "pt"
    assert store.transcript(job.id, Source.CAPTIONS).segments == [Segment(0, "oi")]


def test_switching_sources_keeps_each_saved_transcript(store, settings, monkeypatch):
    fetches = fetches_counted(monkeypatch, captions(Segment(0, "hi")))
    whispered = []
    monkeypatch.setattr(
        worker, "transcribe_audio", lambda *a: whispered.append(a) or spoken(Segment(0, "falado"))
    )
    job = claimed(store)
    worker.process(job, store, settings, client=None)
    for source in (Source.AUDIO, Source.CAPTIONS, Source.AUDIO):
        store.requeue(job.id, source=source)
        worker.process(store.claim_next(), store, settings, client=None)
    assert (len(fetches), len(whispered)) == (1, 1)
    done = store.get(job.id)
    assert (done.summary.source, done.summary.video_language) == (Source.AUDIO, "pt")


def test_resummarizing_skips_the_video_info_already_stored(store, settings, monkeypatch):
    fetches_counted(monkeypatch, captions(Segment(0, "hi")))
    job = claimed(store)
    worker.process(job, store, settings, client=None)

    def forbidden(*a):
        raise AssertionError("title and duration are already stored")

    monkeypatch.setattr(worker.youtube, "fetch_metadata", forbidden)
    assert resummarize(store, settings, job.id, "Spanish").status is Status.DONE


def test_chapters_are_stored_and_reach_summarize(store, settings, monkeypatch):
    chapters = (Chapter(0, "Intro"), Chapter(95, "Main"))
    monkeypatch.setattr(worker.youtube, "fetch_metadata", lambda vid, *_: Metadata("t", 1, chapters))
    monkeypatch.setattr(worker.youtube, "fetch_transcript", lambda *a: captions(Segment(0, "hi")))
    seen = []
    monkeypatch.setattr(worker, "summarize", lambda *a, **k: seen.append(k["chapters"]) or Summary([], "s"))
    job = claimed(store)
    worker.process(job, store, settings, client=None)
    assert store.get(job.id).chapters == chapters
    assert seen == [chapters]


def test_a_video_summarized_before_chapters_were_saved_fetches_them_once(store, settings, monkeypatch):
    fetches_counted(monkeypatch, captions(Segment(0, "hi")))
    job = claimed(store)
    store.set_metadata(job.id, Metadata("Old title", 61, None))
    lookups = []
    monkeypatch.setattr(
        worker.youtube, "fetch_metadata", lambda vid, *_: lookups.append(vid) or Metadata(None, None, ())
    )
    worker.process(job, store, settings, client=None)
    resummarize(store, settings, job.id, "Spanish")
    done = store.get(job.id)
    assert (len(lookups), done.title, done.chapters) == (1, "Old title", ())


def test_job_length_reaches_the_summarizer_and_is_stored(store, settings, monkeypatch):
    seen = []

    def fake_summarize(segments, title, settings, client, on_progress, **_):
        seen.append(settings.length)
        return Summary([Topic("t", "e", "00:00")], "s")

    monkeypatch.setattr(worker.youtube, "fetch_transcript", lambda vid, *_: captions(Segment(0, "hi")))
    monkeypatch.setattr(worker, "summarize", fake_summarize)
    store.enqueue(URL, EN, Source.CAPTIONS, Length.SHORT)
    job = store.claim_next()
    worker.process(job, store, settings, client=None)
    assert seen == [Length.SHORT]
    assert store.get(job.id).summary.length is Length.SHORT
