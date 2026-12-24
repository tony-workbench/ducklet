"""The scripts that make voices, sounds, recordings and practice problems, and the cloned voice of review-audio: what a
dry run prints, what a real run sends (to stand-ins), and that no key is printed."""

import importlib.util
import io
import json
from pathlib import Path

import evalkit
import pytest
from conftest import Wire, http_error, no_network

from ducklet import elevenlabs
from ducklet.config import FRIENDS
from ducklet.voice_settings import VoiceSettings

ROOT = Path(__file__).resolve().parents[1]
KEY = "el-" + "made-up-" * 3 + "9876"  # built at run time: not a real key


@pytest.fixture(autouse=True)
def own_ledger(monkeypatch, tmp_path):
    monkeypatch.setattr(evalkit, "LOCAL", tmp_path / "evals")


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# --- design_voices -------------------------------------------------------------------------------------------


def test_design_voices_dry_run_prints_every_description_and_sends_nothing(monkeypatch, capsys):
    script = load("design_voices")
    monkeypatch.setattr(elevenlabs, "_open", no_network)
    assert script.main(["--dry-run"]) == 0
    said = capsys.readouterr()
    out = said.err
    assert json.loads(said.out)["friends"] == list(FRIENDS)  # stdout holds one line, for a program
    for friend, who in FRIENDS.items():
        assert who["name"] in out and script.description(friend) in out and script.sample(friend) in out
        assert 100 <= len(script.sample(friend)) <= 1000 and 20 <= len(script.description(friend)) <= 1000
        assert "lines start" not in script.description(friend)  # a voice, not how lines are worded
    assert script.description("leo").startswith("Young American man") and "baritone" in script.description("leo")
    assert script.description("mia").startswith("Young American woman")
    assert len({script.description(f) for f in script.SOUND}) == len(script.SOUND) == 5  # each friend sounds different
    assert "characters of speech would be paid for" in out
    with pytest.raises(SystemExit) as stop:
        script.main(["--friends", "nobody"])
    assert stop.value.code == 2 and "unknown friend: nobody" in capsys.readouterr().err


def test_design_voices_saves_ids_the_account_already_has_and_sends_nothing(monkeypatch, capsys, tmp_path):
    script = load("design_voices")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("DUCKLET_STATE", raising=False)
    monkeypatch.setattr(elevenlabs, "_open", no_network)
    assert script.main(["--use", "mia=cgSgspJ2msm6clMCkdW9, leo=bIHbv24MWmeRgasZH58o"]) == 0
    said = capsys.readouterr()
    assert "Mia, Leo." in said.err and json.loads(said.out) == {"saved": ["mia", "leo"], "sent": 0}
    assert script.VoiceSettings(script.load_settings().state_dir).voices() == {
        "mia": "cgSgspJ2msm6clMCkdW9",
        "leo": "bIHbv24MWmeRgasZH58o",
    }
    for wrong in (
        "nobody=cgSgspJ2msm6clMCkdW9",
        "mia=not an id",
        "mia",
        "rin=cgSgspJ2msm6clMCkdW9,kai",
        "rin=cgSgspJ2msm6clMCkdW9,nobody=x",
        "rin=cgSgspJ2msm6clMCkdW9, rin=bIHbv24MWmeRgasZH58o",
    ):
        with pytest.raises(SystemExit) as stop:
            script.main(["--use", wrong])
        assert stop.value.code == 2 and "Not saved" in capsys.readouterr().err
    assert sorted(script.VoiceSettings(script.load_settings().state_dir).voices()) == [
        "leo",
        "mia",
    ]  # a bad list saves nothing


def test_design_voices_writes_the_ids_the_app_reads_and_never_prints_the_key(monkeypatch, capsys, tmp_path):
    script = load("design_voices")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(elevenlabs, "_open", no_network)
    assert script.main(["--yes"]) == 2 and "needs an ElevenLabs key" in capsys.readouterr().err
    monkeypatch.setenv("ELEVENLABS_API_KEY", KEY)
    monkeypatch.delenv("DUCKLET_STATE", raising=False)
    answers = []
    for n, friend in enumerate(FRIENDS):
        if friend == "kai":
            answers.append(http_error(422, {"detail": [{"msg": f"refused {KEY}"}]}))
            continue
        answers += [
            {"previews": [{"generated_voice_id": f"gen{n}", "audio_base_64": "bXAz"}]},
            {"voice_id": f"Voice{n}Abcdefgh"},
        ]
    wire = Wire([], *answers)  # first the free question whether the key works
    monkeypatch.setattr(elevenlabs, "_open", wire)
    assert script.main(["--yes"]) == 1  # Kai's voice was not made
    said = capsys.readouterr()
    assert KEY not in said.out + said.err and "Kai: no voice was made" in said.err
    summary = json.loads(said.out)
    assert summary["failed"] == ["kai"] and summary["made"] == ["leo", "rin", "roxy", "mia"]
    saved = VoiceSettings(tmp_path / ".ducklet")
    assert saved.voices() == {
        "leo": "Voice0Abcdefgh",
        "rin": "Voice1Abcdefgh",
        "roxy": "Voice3Abcdefgh",
        "mia": "Voice4Abcdefgh",
    }
    assert (tmp_path / ".ducklet" / "voice-previews" / "mia.mp3").read_bytes() == b"mp3"
    assert json.loads(wire.requests[1].data)["voice_description"] == script.description("leo")
    assert json.loads(wire.requests[2].data)["voice_name"] == "Ducklet Leo"
    assert {r.host for r in wire.requests} == {"api.elevenlabs.io"}
    wire = Wire([], {"previews": [{"generated_voice_id": "gen9", "audio_base_64": ""}]}, {"voice_id": "Voice9Abcdefgh"})
    monkeypatch.setattr(elevenlabs, "_open", wire)
    assert script.main(["--yes"]) == 0 and len(wire.requests) == 3  # only the friend still without a voice
    assert saved.voices()["kai"] == "Voice9Abcdefgh"
    monkeypatch.setattr(elevenlabs, "_open", no_network)
    assert script.main(["--yes"]) == 0 and "already has a voice" in capsys.readouterr().err


# --- the cloned voice of review-audio ------------------------------------------------------------------------


def test_the_own_voice_is_made_once_from_the_sample_and_the_key_is_never_printed(monkeypatch, tmp_path):
    from ducklet.config import load_settings
    from ducklet.review_audio import make_own_voice, narrator_voice

    settings = load_settings(root=tmp_path, env={})
    said = []
    monkeypatch.setattr(elevenlabs, "_open", no_network)
    sample = tmp_path / "my voice.m4a"
    assert make_own_voice(settings, sample, say=said.append) == 1 and "needs an ElevenLabs key" in said[-1]
    monkeypatch.setenv("ELEVENLABS_API_KEY", KEY)
    assert make_own_voice(settings, sample, say=said.append) == 2 and "at most 10 MB" in said[-1]
    sample.write_bytes(b"recording")
    wire = Wire(http_error(422, {"detail": {"message": f"no {KEY}"}}))
    monkeypatch.setattr(elevenlabs, "_open", wire)
    assert make_own_voice(settings, sample, say=said.append) == 1 and narrator_voice(settings.state_dir) == ""
    wire = Wire({"voice_id": "NarratorVoice1"})
    monkeypatch.setattr(elevenlabs, "_open", wire)
    assert make_own_voice(settings, sample, say=said.append) == 0
    assert narrator_voice(settings.state_dir) == "NarratorVoice1" and not any(KEY in line for line in said)
    (add,) = wire.requests
    assert (
        add.full_url == "https://api.elevenlabs.io/v1/voices/add"
        and b'name="files"; filename="my_voice.m4a"' in add.data
    )


# --- make_sounds ---------------------------------------------------------------------------------------------


def test_make_sounds_dry_run_prints_the_prompts_and_sends_nothing(monkeypatch, capsys):
    script = load("make_sounds")
    monkeypatch.setattr(elevenlabs, "_open", no_network)
    assert script.main(["--dry-run"]) == 0
    said = capsys.readouterr()
    out = said.err
    assert json.loads(said.out)["sent"] == 0
    for name, (prompt, seconds, influence, _) in script.SOUNDS.items():
        assert f"{name}.mp3: {seconds:g} s" in out and prompt in out and 0.5 <= seconds <= 30 and 0 <= influence <= 1
    assert [name for name, sound in script.SOUNDS.items() if sound[3]] == ["room"]  # only the room tone loops
    assert script.SOUNDS["chime"][1] < 1 and script.SOUNDS["end"][1] < 2 and script.SOUNDS["room"][1] == 20
    with pytest.raises(SystemExit) as stop:
        script.main(["--only", "bell"])
    assert stop.value.code == 2
    assert script.OUT == ROOT / "src" / "ducklet" / "ui" / "assets" / "sounds"
    assert json.loads((script.OUT / "sounds.json").read_text()) == script.present(
        script.OUT
    )  # the list matches the files


def test_make_sounds_writes_the_files_and_their_list_and_never_prints_the_key(monkeypatch, capsys, tmp_path):
    script = load("make_sounds")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("DUCKLET_STATE", raising=False)
    out = tmp_path / "no" / "folder" / "yet"
    monkeypatch.setattr(elevenlabs, "_open", no_network)
    assert script.main(["--out", str(out), "--yes"]) == 2 and "needs an ElevenLabs key" in capsys.readouterr().err
    assert not out.exists()
    monkeypatch.setenv("ELEVENLABS_API_KEY", KEY)
    wire = Wire([], b"chime-mp3", http_error(422, {"detail": [{"msg": f"refused {KEY}"}]}), b"room-mp3")
    monkeypatch.setattr(elevenlabs, "_open", wire)
    assert script.main(["--out", str(out), "--yes"]) == 1  # the end phrase failed
    said = capsys.readouterr()
    assert KEY not in said.out + said.err and "end: no sound was made" in said.err
    assert json.loads(said.out) == {"made": ["chime", "room"], "failed": ["end"], "seconds": 20.8}
    assert (out / "chime.mp3").read_bytes() == b"chime-mp3" and (out / "room.mp3").read_bytes() == b"room-mp3"
    assert not (out / "end.mp3").exists() and json.loads((out / "sounds.json").read_text()) == ["chime", "room"]
    sent = [json.loads(r.data) for r in wire.requests[1:]]
    assert [s["text"] for s in sent] == [p for p, *_ in script.SOUNDS.values()]
    assert [(s["duration_seconds"], s["loop"]) for s in sent] == [(0.8, False), (1.8, False), (20.0, True)]
    assert all(r.full_url.startswith("https://api.elevenlabs.io/v1/sound-generation?") for r in wire.requests[1:])

    wire = Wire([], b"end-mp3")  # only the missing sound is made
    monkeypatch.setattr(elevenlabs, "_open", wire)
    assert script.main(["--out", str(out), "--yes"]) == 0 and len(wire.requests) == 2
    assert json.loads((out / "sounds.json").read_text()) == ["chime", "end", "room"]
    wire = Wire([], b"chime-again")
    monkeypatch.setattr(elevenlabs, "_open", wire)
    assert script.main(["--yes", "--out", str(out), "--only", "chime"]) == 0 and len(wire.requests) == 2
    assert (out / "chime.mp3").read_bytes() == b"chime-again"


@pytest.mark.parametrize("name", ["design_voices", "make_sounds"])
def test_nothing_is_paid_for_without_a_yes_and_what_was_spent_is_written_down(monkeypatch, capsys, tmp_path, name):
    script = load(name)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ELEVENLABS_API_KEY", KEY)
    monkeypatch.delenv("DUCKLET_STATE", raising=False)
    out = ["--out", str(tmp_path / "sounds")] if name == "make_sounds" else []
    wire = Wire([])
    monkeypatch.setattr(elevenlabs, "_open", wire)
    monkeypatch.setattr("sys.stdin", io.StringIO(""))  # nobody at a terminal; Windows calls NUL one
    assert script.main(out) == 2 and "Add --yes" in capsys.readouterr().err
    assert len(wire.requests) == 1  # only the free question whether the key works
    broken = Wire([], *[http_error(422, {}) for _ in range(40)])
    monkeypatch.setattr(elevenlabs, "_open", broken)
    assert script.main([*out, "--yes"]) == 1
    (row,) = evalkit.read_lines(tmp_path / "evals" / "spent.jsonl")
    assert row["approved"] > 0 and row["used"] == 0 and row["by"] == "--yes" and KEY not in str(row)


def test_a_dry_run_of_the_recorder_starts_nothing(capsys):
    script = load("record_demo")
    assert script.main(["--all", "--dry-run"]) == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan["sent"] == 0 and plan["sessions"] == plan["at_most"] == 5  # a failed session is not started again


@pytest.fixture
def recorder(monkeypatch, tmp_path):
    script = load("record_demo")
    monkeypatch.setattr(script, "OUT", tmp_path / "demo")
    voices = tmp_path / "voices.json"
    voices.write_text("{}")
    return script, ["--friend", "leo", "--yes", "--voices", str(voices)]


def test_a_recording_that_fails_is_still_written_down_as_spent(monkeypatch, capsys, tmp_path, recorder):
    script, args = recorder

    def failing(friend, keep, voice_ids, ai):
        script.USED["sessions"] += 1
        script.USED["characters"] += 12
        raise SystemExit("No voice for 1 lines")

    monkeypatch.setattr(script, "record", failing)
    with pytest.raises(SystemExit, match="No voice"):
        script.main(args)
    sessions, letters = evalkit.read_lines(tmp_path / "evals" / "spent.jsonl")
    assert (sessions["unit"], sessions["approved"], sessions["used"]) == ("sessions", 1, 1)
    assert (letters["unit"], letters["used"]) == ("characters", 12)
    assert capsys.readouterr().out == ""


def test_the_recorder_asks_whether_the_services_answer_before_it_records(recorder):
    script, _ = recorder

    class Client:
        def __init__(self, refused):
            self.refused, self.asked = refused, []

        def call(self, method, path, body=None):
            self.asked.append(path)
            ready = {"voice_service": "elevenlabs", "elevenlabs_ready": True, "elevenlabs_voices": script.FRIENDS}
            data = {"voice_settings": ready} if path == "/settings" else {"ok": path != self.refused, "error": "no key"}
            return script_answer(data)

    def script_answer(data):
        return type("Answer", (), {"data": data, "status": 200})()

    good = Client("")
    script.set_up(good, None)
    assert good.asked == ["/settings", "/settings/check", "/settings/check/elevenlabs"]
    only_voice = Client("/settings/check")
    script.set_up(only_voice, None, words=False)
    for refused in ("/settings/check", "/settings/check/elevenlabs"):
        with pytest.raises(SystemExit, match="Nothing was recorded. no key"):
            script.set_up(Client(refused), None)


def test_a_damaged_rubric_is_never_written_over(tmp_path):
    script = load("make_twins")
    rubric = tmp_path / "01-sum.rubric.json"
    (tmp_path / "01-sum.md").write_text("# Sum\n\n## The problem\n\nAdd two numbers.\n")
    assert script.read(rubric) == {}
    for damaged in ('{"points": [', "[]"):
        rubric.write_text(damaged)
        with pytest.raises(evalkit.StopRun, match="01-sum.rubric.json"):
            script.one(None, None, tmp_path, "01-sum")
        assert rubric.read_text() == damaged


def test_the_recorder_waits_for_an_answer_that_comes_as_a_job():
    """Between two looks at a job no request is open. On a slow computer the learner once spoke before the friend."""
    script = load("record_demo")

    class Page:
        def on(self, *_):
            pass

    recorder = script.Recorder(Page(), "mia", "Mia", None)
    item = {"x": True, "method": "POST", "path": "/sessions/s-1/reply", "body": {}}
    recorder.items = [{"act": "click", "sel": "button"}, item]
    assert not recorder.pending and recorder.waits()
    item.update(status=200, data={})
    assert not recorder.waits()


def test_a_sentence_the_learner_did_not_wait_for_is_voiced_too(monkeypatch, tmp_path):
    script = load("record_demo")
    assert script.sentences("Oh. Say n is 15.") == ["Oh. Say n is 15."]  # too short alone, too short to stand last
    line = {"text": "Mm, got it. Walk both goes for me. Where does it end up?", "mood": "curious"}
    items = [{"x": True, "data": {"line": line}}, {"act": "click"}]
    missing = {("leo", "Mm, got it. Walk both goes for me."): "curious", ("leo", "Where does it end up?"): "curious"}
    assert script.spoken("leo", items) == missing
    assert [script.unvoiced(friend) for friend in script.FRIENDS] == [{}] * 5
    monkeypatch.setattr(script, "OUT", tmp_path)
    (tmp_path / "recordings").mkdir()
    (tmp_path / "recordings" / "leo.json").write_text(json.dumps({"audio": {"leo": {}}, "items": items}))
    assert missing.items() <= script.unvoiced("leo").items()
