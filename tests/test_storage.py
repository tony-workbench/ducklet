"""Nothing the learner made is lost: a full disk, a kill in the middle of a save, a damaged file, a bad row, a file of
a newer version, two writers at once, and any order of operations."""

import json
import multiprocessing
import os
import random
import signal
import stat
import threading
import time

import pytest
from conftest import serving

from ducklet import files
from ducklet.aiservice import AIService
from ducklet.coding import Coding
from ducklet.feedback import Feedback
from ducklet.files import StorageError, read_json, write_bytes, write_json
from ducklet.lessons import find_lesson
from ducklet.review_audio import narrator_voice
from ducklet.sessionview import CARD_SHOWN
from ducklet.store import BOX_DAYS, DAY, Store
from ducklet.voice_settings import VoiceSettings

posix = pytest.mark.skipif(os.name != "posix", reason="file modes and signals are POSIX")


def card(n=1, **more):
    return {
        "id": f"demo/tea#p{n}",
        "lesson": "demo/tea",
        "title": "Tea",
        "point": f"p{n}",
        "name": f"Point {n}",
        "front": "Why?",
        "back": "because",
        "section": "",
        "status": "vague",
        "hint": 0,
        "box": 0,
        "due": 5.0,
        "made": 1.0,
        "history": [],
        **more,
    }


def test_a_file_in_use_for_a_moment_is_tried_again_and_one_in_use_for_good_is_an_error(tmp_path, monkeypatch):
    path, real, refusals = tmp_path / "ai.json", os.replace, []
    write_json(path, {"n": 1})

    def busy(*args):
        if refusals and refusals.pop():
            raise PermissionError(13, "The process cannot access the file")
        return real(*args)

    monkeypatch.setattr(files, "BUSY_WAITS", (0, 0, 0))
    monkeypatch.setattr(files.os, "replace", busy)
    refusals += [True] * 3
    write_json(path, {"n": 2})
    assert read_json(path, {}) == {"n": 2} and not refusals
    refusals += [True] * 4
    with pytest.raises(StorageError):
        write_json(path, {"n": 3})
    assert read_json(path, {}) == {"n": 2} and [p.name for p in tmp_path.iterdir()] == ["ai.json"]


def test_a_reader_and_another_program_with_the_file_open_do_not_stop_a_save(tmp_path):
    path, wrong, done = tmp_path / "ai.json", [], threading.Event()
    write_json(path, {"n": 0, "again": 0})

    def read():
        while not done.is_set():
            try:
                data = read_json(path, None)
                assert data["n"] == data["again"]
            except Exception as exc:  # noqa: BLE001 - whatever it is, it fails the test
                wrong.append(exc)
                return

    readers = [threading.Thread(target=read) for _ in range(4)]
    for t in readers:
        t.start()
    for n in range(100):
        write_json(path, {"n": n, "again": n})
    held = path.open("rb")  # as a virus scanner holds it, past every lock of Ducklet's own
    threading.Timer(0.1, held.close).start()
    write_json(path, {"n": 100, "again": 100})
    done.set()
    for t in readers:
        t.join(60)
    assert not wrong and read_json(path, {})["n"] == 100


# one file -----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("step", ["fsync", "replace"])
def test_a_disk_that_refuses_leaves_the_old_file_and_no_half_one(tmp_path, monkeypatch, step):
    path = tmp_path / "cards.json"
    write_json(path, {"cards": [1]})

    def full(*args):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(files.os, step, full)
    with pytest.raises(StorageError) as caught:
        write_json(path, {"cards": []})
    monkeypatch.undo()
    assert read_json(path, {}) == {"cards": [1]} and [p.name for p in tmp_path.iterdir()] == ["cards.json"]
    assert "Nothing was changed" in caught.value.words and isinstance(caught.value.__cause__, OSError)


def _save_for_ever(path, ready):
    n = 0
    while True:
        n += 1
        write_json(path, {"n": n, "text": "x" * 200_000})
        ready.set()


@posix
def test_a_process_killed_while_saving_leaves_a_whole_file(tmp_path):
    path, spawn = tmp_path / "s.json", multiprocessing.get_context("spawn")
    for n in range(3):
        ready = spawn.Event()
        child = spawn.Process(target=_save_for_ever, args=(path, ready), daemon=True)
        child.start()
        assert ready.wait(60)
        time.sleep(0.003 * (n + 1))
        os.kill(child.pid, signal.SIGKILL)
        child.join(60)
        assert len(read_json(path, {})["text"]) == 200_000
    assert not files.damaged(tmp_path)


@pytest.mark.parametrize("raw", [b"", b'{"cards": [', b"\xff\xfe", b"7", b"null", b"[" * 100_000])
def test_a_damaged_file_is_set_aside_and_reported(tmp_path, raw, capsys):
    path = tmp_path / "ai.json"
    path.write_bytes(raw)
    assert read_json(path, {"empty": True}) == {"empty": True}
    [kept] = files.damaged(tmp_path)
    assert kept.startswith("ai.json.damaged-") and (tmp_path / kept).read_bytes() == raw and not path.exists()
    logged = json.loads(capsys.readouterr().err)
    assert logged["code"] == "damaged_file" and logged["kept"] == kept


def test_a_good_file_written_while_a_damaged_one_is_read_stays(tmp_path, monkeypatch):
    path = tmp_path / "cards.json"
    path.write_text("{bad")
    loads = json.loads

    def slow(text):
        monkeypatch.setattr(files.json, "loads", loads)
        write_json(path, {"cards": ["good"]})  # another request, right after the damaged bytes were read
        return loads(text)

    monkeypatch.setattr(files.json, "loads", slow)
    assert read_json(path, {}) == {"cards": ["good"]} and [p.name for p in tmp_path.iterdir()] == ["cards.json"]


def test_an_attempt_without_what_every_attempt_has_is_set_aside(tmp_path):
    path = tmp_path / "c-000000000001.json"
    write_json(path, {"id": "c-000000000001"})
    assert Coding(tmp_path).load("c-000000000001") is None and files.damaged(tmp_path) and not path.exists()


def test_half_a_character_does_not_stop_a_save(tmp_path):
    write_json(tmp_path / "s.json", {"line": "hm \ud83d"})
    assert read_json(tmp_path / "s.json", {}) == {"line": "hm ?"}


def test_a_newer_format_and_a_file_that_cannot_be_opened_are_errors_not_empty(tmp_path):
    path = tmp_path / "cards.json"
    write_json(path, {"format": 9, "cards": []})
    with pytest.raises(StorageError) as caught:
        read_json(path, {}, newest=2)
    assert caught.value.code == "newer_format" and "newer version" in caught.value.words
    assert json.loads(path.read_text())["format"] == 9
    (tmp_path / "folder.json").mkdir()
    with pytest.raises(StorageError):
        read_json(tmp_path / "folder.json", {})


@posix
def test_folders_and_files_are_for_their_owner_only(settings):
    def mode(path):
        return stat.S_IMODE(path.stat().st_mode)

    voices = VoiceSettings(settings.state_dir, env={})  # what the scripts use, without a Store before it
    voices.save_voices({"mia": "Abc123Def456Ghi789Jk"})
    voices.update({"elevenlabs_key": "made-up-key-0000"})
    AIService(settings.state_dir).update_settings({"provider": "gemini", "api_key": "made-up-key-1111"})
    write_bytes(settings.state_dir / "audio" / "a.mp3", b"ID3")
    assert mode(settings.state_dir) == mode(settings.state_dir / "audio") == 0o700
    found = [p for p in settings.state_dir.rglob("*") if p.is_file()]
    assert len(found) == 5 and {mode(p) for p in found} == {0o600}


# the store ----------------------------------------------------------------------------------------------------
def test_a_damaged_card_file_is_never_overwritten(settings):
    store = Store(settings.state_dir)
    (settings.state_dir / "cards.json").write_text('[{"id": "demo/tea#p1", "lesson"')
    assert store.cards() == []
    write_json(settings.state_dir / "cards.json", {"format": 2, "cards": [card()]})
    [kept] = store.damaged()
    assert (settings.state_dir / kept).read_text().startswith('[{"id"') and len(store.cards()) == 1


def test_a_bad_row_hides_itself_only_and_stays_in_the_file(settings):
    with serving(settings) as page:
        bad = [{"id": "demo/tea#x"}, "text", card(3, due="soon"), card(3, box=99)]
        write_json(settings.state_dir / "cards.json", [card(1), *bad])  # the first format was a bare list
        write_json(settings.state_dir / "sessions" / "s-000000000001.json", {"id": "s-000000000001"})
        assert page.get("/lessons")[0] == 200
        assert [c["id"] for c in page.get("/cards?due=1")[1]["cards"]] == ["demo/tea#p1"]
        assert page.get("/sessions/s-000000000001")[0] == 404
        assert page.post("/cards/grade", {"id": "demo/tea#p1", "knew": True, "due": 5.0})[0] == 200
    data = json.loads((settings.state_dir / "cards.json").read_text())
    assert data["format"] == 2 and data["cards"][0]["box"] == 1 and data["unusable"] == bad


def test_what_was_set_aside_is_named_on_the_page(settings):
    with serving(settings) as page:
        (settings.state_dir / "settings.json").write_text("{")
        assert page.get("/settings")[0] == 200
        assert page.get("/settings")[1]["damaged"] == page.get("/lessons")[1]["damaged"] != []


def test_a_disk_that_refuses_is_said_and_the_turn_can_be_sent_again(settings, monkeypatch, capsys):
    with serving(settings) as page:
        _, s = page.post("/sessions", {"lesson": "demo/tea"})
        replace = files.os.replace
        monkeypatch.setattr(files.os, "replace", lambda *a: (_ for _ in ()).throw(OSError(28, "full")))
        status, body = page.post(f"/sessions/{s['id']}/say", {"text": "It is about tannins.", "request_id": "a"})
        assert status == 503 and body["code"] == "storage" and "full" not in body["error"]
        monkeypatch.setattr(files.os, "replace", replace)
        status, body = page.post(f"/sessions/{s['id']}/say", {"text": "It is about tannins.", "request_id": "a"})
        assert status == 200 and body["turn"] == 1
    assert json.loads(capsys.readouterr().err.splitlines()[-1])["code"] == "storage"


def test_every_stored_file_carries_its_format(settings):
    with serving(settings) as page:
        _, s = page.post("/sessions", {"lesson": "demo/tea"})
        page.post(f"/sessions/{s['id']}/finish")
        page.post("/settings", {"friend": "mia", "ai": {"provider": "none"}, "voice_settings": {"denoise": True}})
    for name in ("cards.json", "settings.json", "ai.json", "voice_settings.json", f"sessions/{s['id']}.json"):
        assert isinstance(json.loads((settings.state_dir / name).read_text())["format"], int), name


def test_the_voice_settings_file_of_the_first_version_is_taken_over(settings):
    write_json(settings.state_dir / "partners.json", {"voice_service": "gemini", "elevenlabs_key": "", "denoise": True})
    assert VoiceSettings(settings.state_dir, env={}).saved()["denoise"] is True
    assert (settings.state_dir / "voice_settings.json").exists()
    assert not (settings.state_dir / "partners.json").exists()


def test_a_key_that_cannot_be_opened_is_reported_and_asked_for_again(settings, capsys):
    ai = AIService(settings.state_dir)
    ai.update_settings({"provider": "gemini", "api_key": "made-up-key-1111"})
    (settings.state_dir / "secret.key").write_bytes(os.urandom(32))
    assert AIService(settings.state_dir).settings()["api_key"] == ""
    assert json.loads(capsys.readouterr().err)["code"] == "key_unreadable"


def test_feedback_that_cannot_be_read_is_an_error_not_an_empty_list(settings):
    flags = Feedback(settings.state_dir)
    assert flags.all() == []
    settings.state_dir.mkdir(exist_ok=True)
    (settings.state_dir / "feedback.jsonl").write_bytes(b"\xff\xfe\n")
    with pytest.raises(StorageError):
        flags.all()


# many at once, and in any order -------------------------------------------------------------------------------
def test_writers_at_once_lose_nothing(settings):
    store = Store(settings.state_dir)
    write_json(settings.state_dir / "cards.json", [card(n, hesitant=True) for n in range(40)])

    def work(n):
        if n % 2:
            store.decline_card(f"demo/tea#p{n}")
        else:
            store.grade_card(f"demo/tea#p{n}", True)

    threads = [threading.Thread(target=work, args=(n,)) for n in range(40)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert {(c["point"], c["box"]) for c in store.cards()} == {(f"p{n}", 1) for n in range(0, 40, 2)}


@pytest.mark.parametrize("seed", range(12))
def test_any_order_of_reviews_agrees_with_a_simple_model(settings, seed):
    """Random grades, declines and finished sessions on the real store and on a plain dictionary side by side. Always:
    one card per point, a box within the schedule, a due time that follows from it, and nothing gone unasked."""
    rng, store, now = random.Random(seed), Store(settings.state_dir), 1000.0
    lesson = find_lesson(settings.lessons_dir, "demo/tea")
    model: dict[str, tuple[int, float, bool]] = {}
    for _ in range(60):
        now += rng.choice([1, DAY, 9 * DAY])
        cid = f"demo/tea#p{rng.randint(1, 3)}"
        step = rng.choice(["grade", "stale", "decline", "finish"])
        if step == "grade":
            knew = rng.random() < 0.6
            assert (store.grade_card(cid, knew, now=now) is None) == (cid not in model)
            if cid in model:
                box = min(model[cid][0] + 1, len(BOX_DAYS) - 1) if knew else 0
                model[cid] = (box, now + BOX_DAYS[box] * DAY, model[cid][2])
        elif step == "stale" and cid in model:
            with pytest.raises(ValueError):
                store.grade_card(cid, True, now=now, expected_due=model[cid][1] - 1)
        elif step == "decline":
            assert store.decline_card(cid) == (cid in model and model[cid][2])
            if cid in model and model[cid][2]:
                del model[cid]
        elif step == "finish":
            points = {}
            for p in lesson.points:
                clear = rng.random() < 0.5
                points[p["id"]] = {
                    "status": "clear" if clear else "vague",
                    "hint": 0,
                    "quotes": ["my words"],
                    "question": "",
                }
                key = f"demo/tea#{p['id']}"
                if not clear:
                    model[key] = (0, now + BOX_DAYS[0] * DAY, False)
                elif key in model:
                    box = min(model[key][0] + 1, len(BOX_DAYS) - 1)
                    model[key] = (box, now + BOX_DAYS[box] * DAY, model[key][2])
            state = {"lesson": "demo/tea", "title": "Tea", "points": points, "review": True, "log": []}
            store.add_cards(state, lesson, now=now)
        found = {c["id"]: (c["box"], c["due"], bool(c.get("hesitant"))) for c in Store(settings.state_dir).cards()}
        assert found == model


def test_a_session_and_a_voice_that_cannot_be_used_are_reported(settings, capsys):
    store = Store(settings.state_dir)
    write_json(store.dir / "sessions" / "s-000000000001.json", {"format": 1, "id": "s-000000000001"})
    assert store.session("s-000000000001") is None and store.sessions() == []
    assert capsys.readouterr().err.count('"code": "unusable_session"') == 2
    assert store.session("s-000000000002") is None and narrator_voice(store.dir) == ""
    assert capsys.readouterr().err == ""  # nothing there is no damage
    (store.dir / "narrator_voice.json").write_text("{")
    assert narrator_voice(store.dir) == "" and "narrator_voice.json" in capsys.readouterr().err


def test_the_page_gets_the_named_fields_of_a_card(settings):
    write_json(settings.state_dir / "cards.json", {"format": 2, "cards": [card(1, private="PRIVATE")]})
    with serving(settings) as page:
        [shown] = page.get("/cards")[1]["cards"]
        graded = page.post("/cards/grade", {"id": "demo/tea#p1", "knew": True})[1]["card"]
    assert set(shown) == set(graded) == set(CARD_SHOWN) - {"hesitant"}
