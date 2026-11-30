import os

from summa import web


def _touch(path, mtime):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x")
    os.utime(path, (mtime, mtime))


def _runs(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(web.shutil, "which", lambda name: "npm")
    monkeypatch.setattr(web.subprocess, "run", lambda cmd, **kw: calls.append(cmd[1:]))
    web.build(tmp_path)
    return calls


def test_fresh_clone_installs_and_builds(tmp_path, monkeypatch):
    _touch(tmp_path / "package-lock.json", 100)
    _touch(tmp_path / "src" / "App.svelte", 100)
    assert _runs(tmp_path, monkeypatch) == [["ci"], ["run", "build"]]


def test_up_to_date_ui_runs_nothing(tmp_path, monkeypatch):
    _touch(tmp_path / "package-lock.json", 100)
    _touch(tmp_path / "src" / "App.svelte", 100)
    _touch(tmp_path / "node_modules" / ".package-lock.json", 200)
    _touch(tmp_path / "node_modules" / "astro" / "index.js", 300)
    _touch(tmp_path / "dist" / "index.html", 200)
    assert _runs(tmp_path, monkeypatch) == []


def test_changed_source_rebuilds_without_reinstalling(tmp_path, monkeypatch):
    _touch(tmp_path / "package-lock.json", 100)
    _touch(tmp_path / "node_modules" / ".package-lock.json", 200)
    _touch(tmp_path / "dist" / "index.html", 200)
    _touch(tmp_path / "src" / "App.svelte", 300)
    assert _runs(tmp_path, monkeypatch) == [["run", "build"]]


def test_changed_lockfile_reinstalls(tmp_path, monkeypatch):
    _touch(tmp_path / "node_modules" / ".package-lock.json", 200)
    _touch(tmp_path / "dist" / "index.html", 200)
    _touch(tmp_path / "package-lock.json", 300)
    assert _runs(tmp_path, monkeypatch) == [["ci"], ["run", "build"]]
