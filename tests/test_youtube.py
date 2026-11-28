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
