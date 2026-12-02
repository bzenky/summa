from summa import cli
from summa.store import Store
from summa.summarize import Summary, Topic

URL = "https://youtu.be/aaaaaaaaaaa"


def test_add_uses_the_given_language_or_the_default(tmp_path, monkeypatch, capsys):
    db = tmp_path / "s.db"
    monkeypatch.setenv("SUMMA_DB", str(db))
    monkeypatch.setenv("SUMMA_LANGUAGE", "German")
    assert cli.main(["add", URL]) == 0
    assert Store(db).get(1).language == "German"
    assert cli.main(["add", "--lang", "auto", URL]) == 0
    assert Store(db).get(1).language == "auto"


def test_show_prints_the_summary_language(tmp_path, monkeypatch, capsys):
    db = tmp_path / "s.db"
    monkeypatch.setenv("SUMMA_DB", str(db))
    store = Store(db)
    job = store.enqueue(URL, "French")
    store.claim_next()
    store.finish(job.id, Summary([Topic("t", "e", "00:05")], "s", "French"), "m")
    cli.main(["show", str(job.id)])
    assert "Language: French" in capsys.readouterr().out


def test_add_with_audio_flag_transcribes_the_audio(tmp_path, monkeypatch, capsys):
    db = tmp_path / "s.db"
    monkeypatch.setenv("SUMMA_DB", str(db))
    assert cli.main(["add", URL]) == 0
    assert Store(db).get(1).source == "captions"
    assert cli.main(["add", "--audio", URL]) == 0
    assert Store(db).get(1).source == "audio"


def test_too_small_context_stops_before_any_command(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SUMMA_DB", str(tmp_path / "s.db"))
    monkeypatch.setenv("SUMMA_NUM_CTX", "2048")
    assert cli.main(["list"]) == 2
    assert "SUMMA_NUM_CTX is 2048, but summa needs at least 4096" in capsys.readouterr().err


def test_a_setting_that_is_not_a_number_is_named(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SUMMA_DB", str(tmp_path / "s.db"))
    monkeypatch.setenv("SUMMA_NUM_CTX", "16k")
    assert cli.main(["list"]) == 2
    assert "SUMMA_NUM_CTX must be a whole number, not '16k'" in capsys.readouterr().err
