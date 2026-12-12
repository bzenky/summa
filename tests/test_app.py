import httpx
import pytest
from fastapi.testclient import TestClient

from summa import app as app_module
from summa.app import create_app
from summa.config import Length, Settings
from summa.progress import Progress, Step
from summa.store import Source, Store
from summa.summarize import Summary, Topic

URL = "https://youtu.be/jNQXAC9IVRw"
BASE = "http://127.0.0.1:8000"


@pytest.fixture
def client(tmp_path):
    settings = Settings(tmp_path / "summa.db", "http://ollama.test", "m:1", 16384, "English")
    with TestClient(create_app(settings, start_worker=False), base_url=BASE) as c:
        yield c


def test_post_then_get_shows_queued(client):
    created = client.post("/api/jobs", json={"url": URL})
    assert created.status_code == 201
    job = created.json()
    assert (job["status"], job["video_id"]) == ("queued", "jNQXAC9IVRw")
    assert client.get(f"/api/jobs/{job['id']}").json()["status"] == "queued"
    assert [j["id"] for j in client.get("/api/jobs").json()] == [job["id"]]


def test_post_same_video_twice_is_one_job(client):
    a = client.post("/api/jobs", json={"url": URL}).json()
    b = client.post("/api/jobs", json={"url": "jNQXAC9IVRw"}).json()
    assert a["id"] == b["id"]


def test_bad_url_is_400(client):
    assert client.post("/api/jobs", json={"url": "junk"}).status_code == 400


def test_unknown_job_is_404(client):
    assert client.get("/api/jobs/99").status_code == 404
    assert client.delete("/api/jobs/99").status_code == 404


def test_delete_removes_job(client):
    job = client.post("/api/jobs", json={"url": URL}).json()
    assert client.delete(f"/api/jobs/{job['id']}").status_code == 204
    assert client.get("/api/jobs").json() == []


def finish_job(client, tmp_path, end):
    job = client.post("/api/jobs", json={"url": URL}).json()
    store = Store(tmp_path / "summa.db")
    store.claim_next()
    end(store, job["id"])
    return job["id"]


def test_requeue_failed_job(client, tmp_path):
    job_id = finish_job(client, tmp_path, lambda s, i: s.fail(i, "boom"))
    assert client.get(f"/api/jobs/{job_id}").json()["error"] == "boom"
    requeued = client.post(f"/api/jobs/{job_id}/requeue")
    assert requeued.status_code == 200
    assert (requeued.json()["status"], requeued.json()["error"]) == ("queued", None)


def test_requeue_done_job_keeps_summary(client, tmp_path):
    summary = Summary([Topic("t", "e", "00:05")], "s")
    job_id = finish_job(client, tmp_path, lambda s, i: s.finish(i, summary, "m"))
    requeued = client.post(f"/api/jobs/{job_id}/requeue").json()
    assert requeued["status"] == "queued"
    assert requeued["summary"]["summary"] == "s"


def test_requeue_queued_or_running_is_409_and_unknown_is_404(client, tmp_path):
    job = client.post("/api/jobs", json={"url": URL}).json()
    assert client.post(f"/api/jobs/{job['id']}/requeue").status_code == 409
    Store(tmp_path / "summa.db").claim_next()
    assert client.post(f"/api/jobs/{job['id']}/requeue").status_code == 409
    assert client.post("/api/jobs/99/requeue").status_code == 404


def test_retry_endpoint_is_gone(client):
    job = client.post("/api/jobs", json={"url": URL}).json()
    assert client.post(f"/api/jobs/{job['id']}/retry").status_code in (404, 405)


def test_job_json_includes_progress(client, tmp_path):
    job = client.post("/api/jobs", json={"url": URL}).json()
    store = Store(tmp_path / "summa.db")
    store.claim_next()
    store.set_progress(job["id"], Progress(Step.SUMMARIZING, 2, 5))
    assert client.get(f"/api/jobs/{job['id']}").json()["progress"] == {"step": "summarizing", "done": 2, "total": 5}


def test_built_site_is_served_at_root(tmp_path, monkeypatch):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<h1>built</h1>")
    monkeypatch.setattr(app_module, "DIST", dist)
    settings = Settings(tmp_path / "s.db", "http://ollama.test", "m:1", 16384, "English")
    with TestClient(create_app(settings, start_worker=False), base_url=BASE) as c:
        assert "built" in c.get("/").text
        assert c.get("/api/jobs").json() == []


def test_pages_are_revalidated_and_hashed_assets_cached_for_good(tmp_path, monkeypatch):
    dist = tmp_path / "dist"
    (dist / "video").mkdir(parents=True)
    (dist / "_astro").mkdir()
    (dist / "index.html").write_text("home")
    (dist / "video" / "index.html").write_text("video")
    (dist / "_astro" / "app.abc123.js").write_text("js")
    monkeypatch.setattr(app_module, "DIST", dist)
    settings = Settings(tmp_path / "s.db", "http://ollama.test", "m:1", 16384, "English")
    with TestClient(create_app(settings, start_worker=False), base_url=BASE) as c:
        assert c.get("/").headers["cache-control"] == "no-cache"
        assert c.get("/video/?id=1").headers["cache-control"] == "no-cache"
        assert "immutable" in c.get("/_astro/app.abc123.js").headers["cache-control"]


def test_missing_build_gives_503_page_and_api_still_works(client, tmp_path, monkeypatch):
    monkeypatch.setattr(app_module, "DIST", tmp_path / "nope")
    settings = Settings(tmp_path / "s.db", "http://ollama.test", "m:1", 16384, "English")
    with TestClient(create_app(settings, start_worker=False), base_url=BASE) as c:
        res = c.get("/")
        assert res.status_code == 503
        assert "Install Node.js" in res.text
        assert c.get("/api/jobs").status_code == 200


def test_missing_language_uses_the_server_default(client):
    assert client.post("/api/jobs", json={"url": URL}).json()["language"] == "English"


def test_language_is_stored_trimmed(client):
    job = client.post("/api/jobs", json={"url": URL, "language": "  Spanish "}).json()
    assert client.get(f"/api/jobs/{job['id']}").json()["language"] == "Spanish"


@pytest.mark.parametrize("language", ["", "   ", "x" * 41])
def test_bad_language_is_rejected(client, language):
    assert client.post("/api/jobs", json={"url": URL, "language": language}).status_code == 422
    assert client.get("/api/jobs").json() == []


def test_posting_a_finished_video_in_another_language_requeues_it(client, tmp_path):
    summary = Summary([Topic("t", "e", "00:05")], "s")
    job_id = finish_job(client, tmp_path, lambda s, i: s.finish(i, summary, "m"))
    same = client.post("/api/jobs", json={"url": URL, "language": "English"}).json()
    assert same["status"] == "done"
    other = client.post("/api/jobs", json={"url": URL, "language": "auto"}).json()
    assert (other["id"], other["status"], other["language"]) == (job_id, "queued", "auto")
    assert other["summary"]["summary"] == "s"


def test_requeue_with_a_language_changes_it(client, tmp_path):
    job_id = finish_job(client, tmp_path, lambda s, i: s.fail(i, "boom"))
    requeued = client.post(f"/api/jobs/{job_id}/requeue", json={"language": "French"})
    assert (requeued.status_code, requeued.json()["language"]) == (200, "French")


def test_requeue_without_a_language_keeps_it(client, tmp_path):
    job_id = finish_job(client, tmp_path, lambda s, i: s.fail(i, "boom"))
    assert client.post(f"/api/jobs/{job_id}/requeue", json={}).json()["language"] == "English"


def test_requeue_rejects_a_bad_language(client, tmp_path):
    job_id = finish_job(client, tmp_path, lambda s, i: s.fail(i, "boom"))
    assert client.post(f"/api/jobs/{job_id}/requeue", json={"language": ""}).status_code == 422


def test_config_reports_the_default_language(client):
    assert client.get("/api/config").json() == {"default_language": "English"}


def test_requeue_with_audio_source(client, tmp_path):
    job_id = finish_job(client, tmp_path, lambda s, i: s.mark_no_captions(i))
    assert client.get(f"/api/jobs/{job_id}").json()["source"] == "captions"
    requeued = client.post(f"/api/jobs/{job_id}/requeue", json={"source": "audio"})
    assert (requeued.status_code, requeued.json()["source"]) == (200, "audio")
    assert "transcript_json" not in requeued.json()


def test_requeue_rejects_an_unknown_source(client, tmp_path):
    job_id = finish_job(client, tmp_path, lambda s, i: s.mark_no_captions(i))
    assert client.post(f"/api/jobs/{job_id}/requeue", json={"source": "ocr"}).status_code == 422


def test_post_with_audio_source(client):
    job = client.post("/api/jobs", json={"url": URL, "source": "audio"}).json()
    assert job["source"] == "audio"
    assert client.post("/api/jobs", json={"url": "https://youtu.be/bbbbbbbbbbb"}).json()["source"] == "captions"


def test_cancel_endpoint(client, tmp_path):
    job = client.post("/api/jobs", json={"url": URL}).json()
    cancelled = client.post(f"/api/jobs/{job['id']}/cancel")
    assert (cancelled.status_code, cancelled.json()["error"]) == (200, "Cancelled")
    assert client.post(f"/api/jobs/{job['id']}/cancel").status_code == 409
    assert client.post("/api/jobs/99/cancel").status_code == 404


def test_status_reports_the_model_and_whether_ollama_has_it(client, monkeypatch):
    pulled = {"models": [{"name": "m:1"}]}
    mock = httpx.MockTransport(lambda r: httpx.Response(200, json=pulled))
    monkeypatch.setattr(app_module, "new_client", lambda: httpx.Client(transport=mock))
    assert client.get("/api/status").json() == {"model": "m:1", "ollama": "ready"}


def test_requeue_with_translate_queues_a_translation(client, tmp_path):
    summary = Summary([Topic("t", "e", "00:05")], "s", "English")
    job_id = finish_job(client, tmp_path, lambda s, i: s.finish(i, summary, "m"))
    requeued = client.post(f"/api/jobs/{job_id}/requeue", json={"language": "French", "translate": True})
    assert requeued.status_code == 200
    assert (requeued.json()["task"], requeued.json()["language"]) == ("translate", "French")


@pytest.mark.parametrize(
    "body", [{"translate": True}, {"language": "auto", "translate": True},
             {"language": "French", "source": "audio", "translate": True}],
)
def test_translate_needs_a_real_language_and_the_same_source(client, tmp_path, body):
    summary = Summary([Topic("t", "e", "00:05")], "s", "English")
    job_id = finish_job(client, tmp_path, lambda s, i: s.finish(i, summary, "m"))
    assert client.post(f"/api/jobs/{job_id}/requeue", json=body).status_code == 400


def test_translate_without_a_summary_is_409(client, tmp_path):
    job_id = finish_job(client, tmp_path, lambda s, i: s.fail(i, "boom"))
    body = {"language": "French", "translate": True}
    assert client.post(f"/api/jobs/{job_id}/requeue", json=body).status_code == 409


def test_cross_site_post_without_a_body_is_refused(client):
    job = client.post("/api/jobs", json={"url": URL}).json()
    res = client.post(f"/api/jobs/{job['id']}/cancel", headers={"Origin": "https://evil.example"})
    assert res.status_code == 403
    assert client.get(f"/api/jobs/{job['id']}").json()["status"] == "queued"


def test_same_origin_post_and_requests_without_origin_pass(client):
    job = client.post("/api/jobs", json={"url": URL}, headers={"Origin": BASE}).json()
    assert client.post(f"/api/jobs/{job['id']}/cancel").status_code == 200


def test_dev_server_proxy_origin_passes(client):
    # The Astro dev server forwards /api with its own Host and Origin, localhost:4321.
    dev = {"Host": "localhost:4321", "Origin": "http://localhost:4321"}
    assert client.post("/api/jobs", json={"url": URL}, headers=dev).status_code == 201


def test_unknown_host_is_refused_on_loopback(client):
    # A DNS-rebinding page reaches 127.0.0.1 under its own name.
    assert client.get("/api/jobs", headers={"Host": "evil.example:8000"}).status_code == 400


def test_any_host_is_accepted_when_bound_to_all_interfaces(tmp_path):
    settings = Settings(tmp_path / "s.db", "http://ollama.test", "m:1", 16384, "English")
    app = create_app(settings, start_worker=False, host="0.0.0.0")
    with TestClient(app, base_url="http://192.168.1.20:8000") as c:
        assert c.get("/api/jobs").status_code == 200
        res = c.post("/api/jobs", json={"url": URL}, headers={"Origin": "https://evil.example"})
        assert res.status_code == 403


def ask_ready(client, tmp_path, monkeypatch, words=("hello",)):
    from summa.youtube import Segment, Transcript

    job_id = finish_job(client, tmp_path, lambda s, i: s.finish(i, Summary([], "s"), "m:1"))
    Store(tmp_path / "summa.db").save_transcript(
        job_id, Transcript(Source.CAPTIONS, [Segment(i * 30, w) for i, w in enumerate(words)], "en")
    )
    content = '{"answer": [{"start": "00:00", "text": "It says hello."}]}'
    monkeypatch.setattr(
        app_module, "new_client",
        lambda: httpx.Client(transport=httpx.MockTransport(
            lambda r: httpx.Response(200, json={"message": {"content": content}})
        )),
    )
    return job_id


def test_asked_questions_are_saved_newest_first(client, tmp_path, monkeypatch):
    job_id = ask_ready(client, tmp_path, monkeypatch)
    for q in ("first?", "second?"):
        assert client.post(f"/api/jobs/{job_id}/questions", json={"question": q}).status_code == 201
    listed = client.get(f"/api/jobs/{job_id}/questions").json()
    assert [(q["question"], q["answer"], q["model"]) for q in listed["questions"]] == [
        ("second?", "[00:00] It says hello.", "m:1"),
        ("first?", "[00:00] It says hello.", "m:1"),
    ]


def test_deleting_a_question_or_its_video_removes_it(client, tmp_path, monkeypatch):
    job_id = ask_ready(client, tmp_path, monkeypatch)
    first = client.post(f"/api/jobs/{job_id}/questions", json={"question": "a?"}).json()
    client.post(f"/api/jobs/{job_id}/questions", json={"question": "b?"})
    assert client.delete(f"/api/jobs/{job_id + 1}/questions/{first['id']}").status_code == 404
    assert client.delete(f"/api/jobs/{job_id}/questions/{first['id']}").status_code == 204
    assert [q["question"] for q in client.get(f"/api/jobs/{job_id}/questions").json()["questions"]] == ["b?"]
    client.delete(f"/api/jobs/{job_id}")
    assert Store(tmp_path / "summa.db").questions(job_id) == []


def test_asking_needs_a_summary_and_a_question(client, tmp_path, monkeypatch):
    queued = client.post("/api/jobs", json={"url": "https://youtu.be/aaaaaaaaaaa"}).json()
    assert client.post(f"/api/jobs/{queued['id']}/questions", json={"question": "q"}).status_code == 409
    assert client.get(f"/api/jobs/{queued['id']}/questions").json() == {"questions": []}
    job_id = ask_ready(client, tmp_path, monkeypatch)
    assert client.post(f"/api/jobs/{job_id}/questions", json={"question": "  "}).status_code == 422


def test_asking_uses_the_transcript_the_summary_was_made_from(client, tmp_path, monkeypatch):
    job_id = ask_ready(client, tmp_path, monkeypatch)
    store = Store(tmp_path / "summa.db")
    store.requeue(job_id, source=Source.AUDIO)
    store.claim_next()
    store.fail(job_id, "boom")
    assert client.post(f"/api/jobs/{job_id}/questions", json={"question": "q?"}).status_code == 201


def test_post_and_requeue_set_the_length(client, tmp_path):
    created = client.post("/api/jobs", json={"url": "https://youtu.be/aaaaaaaaaaa", "length": "short"})
    assert created.json()["length"] == "short"
    assert client.post("/api/jobs", json={"url": "https://youtu.be/bbbbbbbbbbb"}).json()["length"] == "standard"
    assert client.post("/api/jobs", json={"url": "https://youtu.be/ccccccccccc", "length": "huge"}).status_code == 422


def test_translate_keeps_the_summary_length(client, tmp_path):
    summary = Summary([Topic("t", "e", "00:05")], "s", "English")
    job_id = finish_job(client, tmp_path, lambda s, i: s.finish(i, summary, "m"))
    body = {"language": "French", "length": "detailed", "translate": True}
    assert client.post(f"/api/jobs/{job_id}/requeue", json=body).status_code == 400
    resummarize = client.post(f"/api/jobs/{job_id}/requeue", json={"length": "detailed"})
    assert (resummarize.json()["task"], resummarize.json()["length"]) == ("summarize", "detailed")
