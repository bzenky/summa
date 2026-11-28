import pytest
from fastapi.testclient import TestClient

from summa.app import create_app
from summa.config import Settings
from summa.store import Store

URL = "https://youtu.be/jNQXAC9IVRw"


@pytest.fixture
def client(tmp_path):
    settings = Settings(tmp_path / "summa.db", "http://ollama.test", "m:1", 16384, "English")
    with TestClient(create_app(settings, start_worker=False)) as c:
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


def test_retry_requeues_failed_job(client, tmp_path):
    job = client.post("/api/jobs", json={"url": URL}).json()
    store = Store(tmp_path / "summa.db")
    store.claim_next()
    store.fail(job["id"], "boom")
    assert client.get(f"/api/jobs/{job['id']}").json()["error"] == "boom"
    retried = client.post(f"/api/jobs/{job['id']}/retry").json()
    assert (retried["status"], retried["error"]) == ("queued", None)


def test_index_page_served(client):
    res = client.get("/")
    assert res.status_code == 200
    assert "summa" in res.text
