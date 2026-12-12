import pytest
from fastapi.testclient import TestClient

from summa import cli, playlists, youtube
from summa.app import create_app
from summa.config import Length, Settings
from summa.store import Source, Status, Store
from summa.summarize import Summary

LIST = "https://www.youtube.com/playlist?list=PLabc123"
IDS = [f"video{i:06d}" for i in range(30)]


@pytest.mark.parametrize("url, expected", [
    (LIST, "PLabc123"),
    ("youtube.com/playlist?list=PLabc123&si=x", "PLabc123"),
    ("https://m.youtube.com/playlist/?list=WL", "WL"),
    # A video opened from a playlist summarizes just that video.
    ("https://www.youtube.com/watch?v=jNQXAC9IVRw&list=PLabc123", None),
    ("https://youtu.be/jNQXAC9IVRw?list=PLabc123", None),
    ("https://example.com/playlist?list=PLabc123", None),
    ("https://www.youtube.com/playlist", None),
])
def test_only_playlist_page_links_are_playlists(url, expected):
    assert youtube.parse_playlist_id(url) == expected


def test_fetch_playlist_keeps_only_playable_videos(monkeypatch):
    import yt_dlp

    class YDL:
        def __init__(self, opts):
            assert opts["extract_flat"] == "in_playlist"

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def extract_info(self, url, download):
            return {"title": "Talks", "entries": [
                {"id": "jNQXAC9IVRw", "title": "Me at the zoo"},
                {"id": "aaaaaaaaaaa", "title": "[Private video]"},
                {"id": "bbbbbbbbbbb", "title": "[Deleted video]"},
                None,
                {"id": "ccccccccccc", "title": None},
            ]}

    monkeypatch.setattr(yt_dlp, "YoutubeDL", YDL)
    assert youtube.fetch_playlist("PLabc123") == youtube.Playlist("Talks", ["jNQXAC9IVRw", "ccccccccccc"])


@pytest.fixture
def listing(monkeypatch):
    monkeypatch.setattr(youtube, "fetch_playlist", lambda list_id, cookies: youtube.Playlist("Talks", IDS + IDS[:2]))


def test_queue_caps_each_paste_and_the_next_paste_continues(tmp_path, listing):
    store = Store(tmp_path / "s.db")
    first = playlists.queue(store, LIST, "English", Source.CAPTIONS, Length.STANDARD, None)
    assert first == playlists.Queued("Talks", queued=25, skipped=0, remaining=5)
    assert [j.video_id for j in reversed(store.list_jobs())] == IDS[:25]
    second = playlists.queue(store, LIST, "English", Source.CAPTIONS, Length.STANDARD, None)
    assert second == playlists.Queued("Talks", queued=5, skipped=25, remaining=0)


def test_queue_skips_known_videos_but_retries_failed_ones(tmp_path, listing):
    store = Store(tmp_path / "s.db")
    done = store.enqueue(IDS[0], "Spanish")
    failed = store.enqueue(IDS[1], "English")
    store.claim_next()
    store.claim_next()
    store.finish(done.id, Summary([], "s"), "m")
    store.fail(failed.id, "boom")
    result = playlists.queue(store, LIST, "English", Source.AUDIO, Length.STANDARD, None)
    assert (result.queued, result.skipped) == (25, 1)
    # A summarized video is left as it is, even in another language.
    assert store.get(done.id).language == "Spanish"
    assert store.get(failed.id).status is Status.QUEUED


def test_playlist_endpoint_queues_and_reports(tmp_path, listing):
    settings = Settings(tmp_path / "s.db", "http://ollama.test", "m:1", 16384, "English")
    with TestClient(create_app(settings, start_worker=False), base_url="http://127.0.0.1:8000") as client:
        reply = client.post("/api/playlists", json={"url": LIST, "language": "English"})
        assert reply.status_code == 201
        assert reply.json() == {"title": "Talks", "queued": 25, "skipped": 0, "remaining": 5}
        assert len(client.get("/api/jobs").json()) == 25
        assert client.post("/api/playlists", json={"url": "https://youtu.be/jNQXAC9IVRw"}).status_code == 400


def test_cli_add_accepts_a_playlist(tmp_path, monkeypatch, capsys, listing):
    monkeypatch.setenv("SUMMA_DB", str(tmp_path / "s.db"))
    assert cli.main(["add", LIST]) == 0
    assert "Talks: queued 25" in capsys.readouterr().out
