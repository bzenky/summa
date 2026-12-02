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
    from types import SimpleNamespace

    return SimpleNamespace(language_code=code, is_generated=generated)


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
    assert youtube.fetch_metadata(VID) == youtube.Metadata(None, None)
    assert VID in caplog.text
    assert "not a bot" in caplog.text
