import pytest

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
