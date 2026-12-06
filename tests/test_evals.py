import json

import pytest

from summa import cli, evals
from summa.store import Store
from summa.summarize import Summary, Topic
from summa.youtube import Chapter, Metadata, Segment, Source, Transcript

URL = "https://youtu.be/aaaaaaaaaaa"


def summary(*starts):
    return Summary([Topic(f"t{s}", "e", s) for s in starts], "s")


def test_largest_gap_counts_the_start_and_the_end_of_the_video():
    assert evals.largest_gap(summary("01:00", "02:00"), 600) == 480
    assert evals.largest_gap(summary("05:00", "06:00"), 400) == 300
    assert evals.largest_gap(summary(), 90) == 90


def test_a_chapter_is_covered_by_a_topic_starting_in_it():
    chapters = [Chapter(0, "a"), Chapter(120, "b"), Chapter(300, "c"), Chapter(330, "short")]
    # 01:50 falls in the block before "b" starts, so it counts for "b"; "short" is not scored.
    assert evals.chapter_coverage(summary("00:30", "01:50"), chapters, 600) == (2, 3)
    assert evals.chapter_coverage(summary("00:30"), [Chapter(0, "a")], 30) is None


@pytest.fixture
def db(tmp_path, monkeypatch):
    path = tmp_path / "s.db"
    monkeypatch.setenv("SUMMA_DB", str(path))
    store = Store(path)
    job = store.enqueue(URL, "English")
    store.set_metadata(job.id, Metadata("A video", 600, (Chapter(0, "a"), Chapter(300, "b"))))
    store.save_transcript(
        job.id, Transcript(Source.CAPTIONS, [Segment(i * 30, "hi") for i in range(20)], "en")
    )
    return path


def fake_summarize(topics):
    def summarize(segments, title, settings, client, on_progress, chapters, on_snap):
        assert settings.seed == evals.SEED
        on_snap(1)
        return summary(*topics)

    return summarize


def test_eval_scores_saved_transcripts_and_compares_two_runs(db, monkeypatch, capsys):
    monkeypatch.setattr(evals.youtube, "fetch_metadata", lambda *a: pytest.fail("chapters are stored"))
    monkeypatch.setattr(evals, "summarize", fake_summarize(["00:00"]))
    assert cli.main(["eval", "--label", "before"]) == 0
    monkeypatch.setattr(evals, "summarize", fake_summarize(["00:00", "05:00"]))
    assert cli.main(["eval", "--label", "after"]) == 0

    before, after = (next((db.parent / "evals").glob(f"*-{label}.json")) for label in ("before", "after"))
    saved = json.loads(after.read_text())["videos"][0]
    assert saved["score"]["chapters_covered"] == 2 and saved["summary"]["topics"]
    capsys.readouterr()
    assert cli.main(["eval", "--compare", "before", str(after)]) == 0
    out = capsys.readouterr().out
    assert "A video" in out and "1/2 → 2/2" in out and "1 → 2" in out


def test_eval_looks_up_chapters_once_for_jobs_from_before_chapters(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SUMMA_DB", str(tmp_path / "s.db"))
    store = Store(tmp_path / "s.db")
    job = store.enqueue(URL, "English")
    store.save_transcript(job.id, Transcript(Source.CAPTIONS, [Segment(0, "hi")], "en"))
    lookups = []
    monkeypatch.setattr(
        evals.youtube, "fetch_metadata", lambda *a: lookups.append(a) or Metadata("T", 60, ())
    )
    monkeypatch.setattr(evals, "summarize", fake_summarize(["00:00"]))
    assert cli.main(["eval"]) == 0
    assert cli.main(["eval"]) == 0
    assert len(lookups) == 1 and store.get(job.id).chapters == ()
