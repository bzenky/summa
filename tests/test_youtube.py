import pytest

from summa import youtube
from summa.youtube import parse_video_id

VID = "jNQXAC9IVRw"


@pytest.mark.parametrize(
    "url",
    [
        f"https://www.youtube.com/watch?v={VID}",
        f"https://www.youtube.com/watch?v={VID}&t=42s&list=abc",
        f"https://youtu.be/{VID}",
        f"https://youtu.be/{VID}?t=10",
        f"https://www.youtube.com/shorts/{VID}",
        f"https://www.youtube.com/embed/{VID}",
        f"https://www.youtube.com/live/{VID}?feature=share",
        f"https://m.youtube.com/watch?v={VID}",
        f"https://music.youtube.com/watch?v={VID}",
        f"youtube.com/watch?v={VID}",
        f"  {VID}  ",
        VID,
    ],
)
def test_parse_video_id_accepts(url):
    assert parse_video_id(url) == VID


@pytest.mark.parametrize(
    "junk",
    [
        "",
        "hello",
        "https://example.com/watch?v=jNQXAC9IVRw",
        "https://www.youtube.com/watch?v=short",
        "https://www.youtube.com/",
        "https://www.youtube.com/channel/UCxxxxxxxxxxxxxxxxxxxxxx",
        "jNQXAC9IVRw!",
    ],
)
def test_parse_video_id_rejects(junk):
    with pytest.raises(ValueError):
        parse_video_id(junk)


def test_cookies_file_is_loaded_into_the_transcript_session(tmp_path):
    from summa.youtube import _session

    path = tmp_path / "cookies.txt"
    path.write_text(
        "# Netscape HTTP Cookie File\n"
        ".youtube.com\tTRUE\t/\tTRUE\t2000000000\tSID\tabc\n"
    )
    session = _session(path)
    assert session.cookies.get("SID", domain=".youtube.com") == "abc"
    assert _session(None) is None


def track(code, generated=True):
    return youtube.Track(code, generated)


def test_a_track_in_the_summary_language_beats_the_first_track():
    from summa.youtube import choose_track

    dubbed, original, spanish = track("en"), track("pt"), track("es")
    assert choose_track([dubbed, original, spanish], "Brazilian Portuguese") is original


def test_creator_captions_win_within_the_summary_language_and_without_a_match():
    from summa.youtube import choose_track

    auto_pt, manual_pt, manual_fr = track("pt"), track("pt-BR", generated=False), track("fr", generated=False)
    assert choose_track([auto_pt, manual_pt, manual_fr], "Brazilian Portuguese") is manual_pt
    assert choose_track([auto_pt, manual_fr], "German") is manual_fr


@pytest.mark.parametrize("language", ["auto", None, "Klingon"])
def test_without_a_known_summary_language_the_old_order_holds(language):
    from summa.youtube import choose_track

    first, manual = track("en"), track("de", generated=False)
    assert choose_track([first, track("pt")], language) is first
    assert choose_track([first, manual], language) is manual
    assert choose_track([], language) is None


def test_metadata_failure_is_logged_and_leaves_title_unknown(monkeypatch, caplog):
    import yt_dlp

    class Broken:
        def __init__(self, opts):
            pass

        def __enter__(self):
            raise yt_dlp.utils.DownloadError("Sign in to confirm you're not a bot")

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(yt_dlp, "YoutubeDL", Broken)
    assert youtube.fetch_metadata(VID) == youtube.Metadata(None, None, None)
    assert VID in caplog.text
    assert "not a bot" in caplog.text


def _ydl_raising(message):
    import yt_dlp

    class Failing:
        def __init__(self, opts):
            pass

        def __enter__(self):
            raise yt_dlp.utils.DownloadError(message)

        def __exit__(self, *exc):
            return False

    return Failing


def test_blocked_captions_say_to_refresh_the_cookies(monkeypatch, tmp_path):
    from youtube_transcript_api import IpBlocked

    class BlockedApi:
        def __init__(self, http_client=None):
            pass

        def list(self, video_id):
            raise IpBlocked(video_id)

    monkeypatch.setattr(youtube, "YouTubeTranscriptApi", BlockedApi)
    monkeypatch.setattr(youtube, "_session", lambda cookies: None)
    cookies = tmp_path / "cookies.txt"
    with pytest.raises(youtube.YouTubeBlocked, match=r"^YouTube is blocking .*cookies\.txt have probably expired"):
        youtube.fetch_transcript(VID, cookies)
    with pytest.raises(youtube.YouTubeBlocked, match="Set SUMMA_COOKIES"):
        youtube.fetch_transcript(VID)


def test_bot_check_on_audio_download_says_to_refresh_the_cookies(monkeypatch, tmp_path):
    import yt_dlp

    # YouTube's own text, with its curly apostrophe.
    message = "ERROR: [youtube] MN9dGgmLyso: Sign in to confirm you\u2019re not a bot. Use --cookies"
    monkeypatch.setattr(yt_dlp, "YoutubeDL", _ydl_raising(message))
    with pytest.raises(youtube.YouTubeBlocked, match="Set SUMMA_COOKIES"):
        youtube.download_audio(VID, tmp_path)


def test_other_download_errors_pass_through(monkeypatch, tmp_path):
    import yt_dlp

    monkeypatch.setattr(yt_dlp, "YoutubeDL", _ydl_raising("This video is unavailable"))
    with pytest.raises(yt_dlp.utils.DownloadError, match="unavailable"):
        youtube.download_audio(VID, tmp_path)


def test_metadata_reads_chapters_and_an_empty_list_means_none(monkeypatch):
    import yt_dlp

    def fake(info):
        class YDL:
            def __init__(self, opts):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def extract_info(self, url, download):
                return info

        return YDL

    monkeypatch.setattr(yt_dlp, "YoutubeDL", fake({
        "title": "T", "duration": 300.0,
        "chapters": [{"start_time": 0.0, "end_time": 95.0, "title": "Intro"},
                     {"start_time": 95.0, "end_time": 300.0, "title": "Main"}],
    }))
    assert youtube.fetch_metadata(VID) == youtube.Metadata(
        "T", 300, (youtube.Chapter(0.0, "Intro"), youtube.Chapter(95.0, "Main"))
    )
    monkeypatch.setattr(yt_dlp, "YoutubeDL", fake({"title": "T", "duration": 300.0, "chapters": None}))
    assert youtube.fetch_metadata(VID).chapters == ()
