"""Clearing up: what goes by age, what never does, and what `delete-all` names and removes."""

import os
import time
from dataclasses import replace

import pytest

from ducklet import housekeeping
from ducklet.__main__ import main

DAY = 86400


@pytest.fixture
def full(settings, monkeypatch, tmp_path):
    """A state folder with old and new files of every kind, and lessons of the learner's own."""
    monkeypatch.setenv("DUCKLET_STATE", str(settings.state_dir))
    monkeypatch.setenv("DUCKLET_LESSONS", str(settings.lessons_dir))
    monkeypatch.chdir(tmp_path)

    def put(name, days=0, folder=settings.state_dir):
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * 1000)
        then = time.time() - days * DAY
        os.utime(path, (then, then))
        return path

    for kind in ("audio/" + "0" * 31 + "{}.mp3", "traces/s-00000000000{}.jsonl", "review-{}.mp3"):
        put(kind.format(1), days=40)
        put(kind.format(2), days=2)
    for name in ("sessions/s-000000000001.json", "code/c-000000000001.json", "cards.json", "secret.key"):
        put(name, days=400)
    put("voice-previews/mia.mp3", days=400)
    put("cards.json.damaged-20260101-000000", days=400)
    put("mine-explained/a.md", folder=settings.lessons_dir)
    put("mine/b.md", folder=settings.lessons_dir)
    return settings


def names(folder):
    return {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}


def test_only_recordings_and_traces_go_by_age(full, capsys):
    before = names(full.state_dir)
    assert main(["clean", "--days", "30"]) == 0
    assert "Would remove 3 files" in capsys.readouterr().out and names(full.state_dir) == before
    assert main(["clean", "--days", "30", "--yes"]) == 0
    assert before - names(full.state_dir) == {f"audio/{'0' * 31}1.mp3", "traces/s-000000000001.jsonl", "review-1.mp3"}
    assert main(["clean", "--days", "30", "--yes"]) == 0 and "older than 30 days" in capsys.readouterr().out
    assert main(["clean"]) == 2 and "DUCKLET_KEEP_DAYS" in capsys.readouterr().err


def test_the_setting_clears_up_at_every_start(full, monkeypatch):
    before = names(full.state_dir)
    assert housekeeping.clean_at_start(full) == 0 and names(full.state_dir) == before  # 0 keeps all
    monkeypatch.setenv("DUCKLET_KEEP_DAYS", "30")
    monkeypatch.setattr("ducklet.web.serve", lambda settings, port: None)
    assert main(["serve"]) == 0
    assert len(before - names(full.state_dir)) == 3


def test_delete_all_names_every_place_and_removes_nothing_until_told(full, capsys):
    lessons = names(full.lessons_dir)
    assert main(["delete-all"]) == 0
    said = capsys.readouterr().out
    for place in (
        "sessions",
        "code",
        "audio",
        "traces",
        "cards.json",
        "secret.key",
        "mine-explained",
        "mine",
        "ElevenLabs",
    ):
        assert place in said, place
    assert names(full.lessons_dir) == lessons and (full.state_dir / "cards.json").exists()
    assert main(["delete-all", "--yes"]) == 0
    assert not full.state_dir.exists()
    assert lessons - names(full.lessons_dir) == {"mine-explained/a.md", "mine/b.md"}
    assert main(["delete-all", "--yes"]) == 0 and "keeps nothing" in capsys.readouterr().out


def test_a_file_that_is_not_ducklets_and_what_a_link_points_to_stay(full, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "thesis.txt").write_text("mine")
    (full.state_dir / "notes.txt").write_text("mine")
    (full.lessons_dir / "mine-link").symlink_to(outside)
    assert housekeeping.delete_all(full) == []
    assert names(full.state_dir) == {"notes.txt"} and (outside / "thesis.txt").exists()


@pytest.fixture
def foreign(full):
    """Files of the learner's own in the folders Ducklet uses, all old enough to go."""
    names = ("audio/my-song.wav", "traces/run.jsonl", "code/thesis.py", "sessions/therapy.txt", "cards.json.bak")
    paths = [full.state_dir / name for name in names] + [full.lessons_dir / "mine" / "photo.png"]
    for path in paths:
        path.write_text("mine")
        os.utime(path, (time.time() - 400 * DAY,) * 2)
    return paths


def test_files_that_are_not_ducklets_are_never_removed_and_are_named(full, foreign, capsys):
    assert main(["clean", "--days", "30", "--yes"]) == 0
    said = capsys.readouterr().out
    assert all(path.exists() for path in foreign) and "Removed 3 files" in said
    assert str(foreign[0]) in said and str(foreign[1]) in said
    assert main(["delete-all", "--yes"]) == 0
    said = capsys.readouterr().out
    assert all(path.exists() and str(path) in said for path in foreign)
    assert names(full.state_dir) == {p.relative_to(full.state_dir).as_posix() for p in foreign[:5]}
    assert not (full.state_dir / "voice-previews").exists() and names(full.lessons_dir / "mine") == {"photo.png"}


@pytest.mark.skipif(os.name != "posix", reason="file modes are POSIX")
def test_a_folder_others_use_too_keeps_its_mode(tmp_path):
    from ducklet.store import Store

    shared, own = tmp_path / "shared", tmp_path / "own"
    for folder in (shared, own):
        folder.mkdir()
        folder.chmod(0o755)
    (shared / "notes.txt").write_text("mine")
    (own / "cards.json").write_text("[]")
    Store(shared), Store(own)
    assert (shared.stat().st_mode & 0o777, own.stat().st_mode & 0o777) == (0o755, 0o700)


def test_every_file_the_app_writes_has_a_place(settings):
    """A new kind of file that `delete-all` does not know fails here."""
    from conftest import serving

    settings = replace(settings, trace=True)
    with serving(settings) as page:
        _, s = page.post("/sessions", {"lesson": "demo/tea"})
        _, s = page.post(f"/sessions/{s['id']}/say", {"text": "It is about tannins."})
        page.post(f"/sessions/{s['id']}/flag", {"index": len(s["log"]) - 1})
        page.post(f"/sessions/{s['id']}/finish")
        page.post("/code", {"lesson": "code/average"})
        voice = {"elevenlabs_key": "made-up-key-0000"}
        page.post("/settings", {"friend": "mia", "ai": {"provider": "none"}, "voice_settings": voice})
        page.app.voice_settings.save_voices({"mia": "Abc123Def456Ghi789Jk"})
    assert housekeeping.delete_all(settings) == [] and not settings.state_dir.exists()


def test_a_port_that_is_taken_is_said_in_words(settings, monkeypatch, tmp_path, capsys):
    import socket

    monkeypatch.chdir(tmp_path)
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        assert main(["serve", "--port", str(taken.getsockname()[1])]) == 1
    assert "--port" in capsys.readouterr().err
