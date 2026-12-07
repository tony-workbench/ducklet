"""scripts/design_voices.py, scripts/make_sounds.py and the cloned voice of review-audio: what a dry run prints,
what a real run sends (to stand-ins), and that no key is printed."""

import importlib.util
import json
from pathlib import Path

from conftest import Wire, http_error, no_network
from studyfriend import elevenlabs
from studyfriend.config import FRIENDS
from studyfriend.partners import Partners

ROOT = Path(__file__).resolve().parents[1]
KEY = "el-" + "made-up-" * 3 + "9876"  # built at run time: not a real key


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
    out = capsys.readouterr().out
    for friend, who in FRIENDS.items():
        assert who["name"] in out and script.description(friend) in out and script.sample(friend) in out
        assert 100 <= len(script.sample(friend)) <= 1000 and 20 <= len(script.description(friend)) <= 1000
        assert "lines start" not in script.description(friend)  # a voice, not how lines are worded
    assert script.description("leo").startswith("Young American man") and "baritone" in script.description("leo")
    assert script.description("mia").startswith("Young American woman")
    assert len({script.description(f) for f in script.SOUND}) == len(script.SOUND) == 5  # each friend sounds different
    assert script.main(["--friends", "nobody"]) == 2


def test_design_voices_saves_ids_the_account_already_has_and_sends_nothing(monkeypatch, capsys, tmp_path):
    script = load("design_voices")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("STUDYFRIEND_STATE", raising=False)
    monkeypatch.setattr(elevenlabs, "_open", no_network)
    assert script.main(["--use", "mia=cgSgspJ2msm6clMCkdW9, leo=bIHbv24MWmeRgasZH58o"]) == 0
    assert "Mia, Leo." in capsys.readouterr().out
    assert script.Partners(script.load_settings().state_dir).voices() == {"mia": "cgSgspJ2msm6clMCkdW9", "leo": "bIHbv24MWmeRgasZH58o"}
    for wrong in ("nobody=cgSgspJ2msm6clMCkdW9", "mia=not an id", "mia", "rin=cgSgspJ2msm6clMCkdW9,kai", "rin=cgSgspJ2msm6clMCkdW9,nobody=x",
                  "rin=cgSgspJ2msm6clMCkdW9, rin=bIHbv24MWmeRgasZH58o"):
        assert script.main(["--use", wrong]) == 2 and "Not saved" in capsys.readouterr().err
    assert sorted(script.Partners(script.load_settings().state_dir).voices()) == ["leo", "mia"]  # a bad list saves nothing


def test_design_voices_writes_the_ids_the_app_reads_and_never_prints_the_key(monkeypatch, capsys, tmp_path):
    script = load("design_voices")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(elevenlabs, "_open", no_network)
    assert script.main([]) == 1 and "needs an ElevenLabs key" in capsys.readouterr().err
    monkeypatch.setenv("ELEVENLABS_API_KEY", KEY)
    monkeypatch.delenv("STUDYFRIEND_STATE", raising=False)
    answers = []
    for n, friend in enumerate(FRIENDS):
        if friend == "kai":
            answers.append(http_error(422, {"detail": [{"msg": f"refused {KEY}"}]}))
            continue
        answers += [{"previews": [{"generated_voice_id": f"gen{n}", "audio_base_64": "bXAz"}]}, {"voice_id": f"Voice{n}Abcdefgh"}]
    wire = Wire(*answers)
    monkeypatch.setattr(elevenlabs, "_open", wire)
    assert script.main([]) == 1  # Kai's voice was not made
    said = capsys.readouterr()
    assert KEY not in said.out + said.err and "Kai: no voice was made" in said.err
    partners = Partners(tmp_path / ".studyfriend")
    assert partners.voices() == {"leo": "Voice0Abcdefgh", "rin": "Voice1Abcdefgh", "roxy": "Voice3Abcdefgh", "mia": "Voice4Abcdefgh"}
    assert (tmp_path / ".studyfriend" / "voice-previews" / "mia.mp3").read_bytes() == b"mp3"
    assert json.loads(wire.requests[0].data)["voice_description"] == script.description("leo")
    assert json.loads(wire.requests[1].data)["voice_name"] == "Ducklet Leo"
    assert {r.host for r in wire.requests} == {"api.elevenlabs.io"}
    wire = Wire({"previews": [{"generated_voice_id": "gen9", "audio_base_64": ""}]}, {"voice_id": "Voice9Abcdefgh"})
    monkeypatch.setattr(elevenlabs, "_open", wire)
    assert script.main([]) == 0 and len(wire.requests) == 2  # only the friend still without a voice
    assert partners.voices()["kai"] == "Voice9Abcdefgh"
    monkeypatch.setattr(elevenlabs, "_open", no_network)
    assert script.main([]) == 0 and "already has a voice" in capsys.readouterr().out


# --- the cloned voice of review-audio ------------------------------------------------------------------------

def test_the_own_voice_is_made_once_from_the_sample_and_the_key_is_never_printed(monkeypatch, tmp_path):
    from studyfriend.config import load_settings
    from studyfriend.review_audio import make_own_voice, narrator_voice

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
    add, = wire.requests
    assert add.full_url == "https://api.elevenlabs.io/v1/voices/add" and b'name="files"; filename="my_voice.m4a"' in add.data


# --- make_sounds ---------------------------------------------------------------------------------------------

def test_make_sounds_dry_run_prints_the_prompts_and_sends_nothing(monkeypatch, capsys):
    script = load("make_sounds")
    monkeypatch.setattr(elevenlabs, "_open", no_network)
    assert script.main(["--dry-run"]) == 0
    out = capsys.readouterr().out
    for name, (prompt, seconds, influence, loop) in script.SOUNDS.items():
        assert f"{name}.mp3: {seconds:g} s" in out and prompt in out and 0.5 <= seconds <= 30 and 0 <= influence <= 1
    assert [name for name, sound in script.SOUNDS.items() if sound[3]] == ["room"]  # only the room tone loops
    assert script.SOUNDS["chime"][1] < 1 and script.SOUNDS["end"][1] < 2 and script.SOUNDS["room"][1] == 20
    assert script.main(["--only", "bell"]) == 2
    assert script.OUT == ROOT / "src" / "studyfriend" / "ui" / "assets" / "sounds"
    assert json.loads((script.OUT / "sounds.json").read_text()) == script.present(script.OUT)  # the list matches the files


def test_make_sounds_writes_the_files_and_their_list_and_never_prints_the_key(monkeypatch, capsys, tmp_path):
    script = load("make_sounds")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("STUDYFRIEND_STATE", raising=False)
    out = tmp_path / "no" / "folder" / "yet"
    monkeypatch.setattr(elevenlabs, "_open", no_network)
    assert script.main(["--out", str(out)]) == 1 and "needs an ElevenLabs key" in capsys.readouterr().err
    assert not out.exists()
    monkeypatch.setenv("ELEVENLABS_API_KEY", KEY)
    wire = Wire(b"chime-mp3", http_error(422, {"detail": [{"msg": f"refused {KEY}"}]}), b"room-mp3")
    monkeypatch.setattr(elevenlabs, "_open", wire)
    assert script.main(["--out", str(out)]) == 1  # the end phrase failed
    said = capsys.readouterr()
    assert KEY not in said.out + said.err and "end: no sound was made" in said.err
    assert (out / "chime.mp3").read_bytes() == b"chime-mp3" and (out / "room.mp3").read_bytes() == b"room-mp3"
    assert not (out / "end.mp3").exists() and json.loads((out / "sounds.json").read_text()) == ["chime", "room"]
    sent = [json.loads(r.data) for r in wire.requests]
    assert [s["text"] for s in sent] == [p for p, *_ in script.SOUNDS.values()]
    assert [(s["duration_seconds"], s["loop"]) for s in sent] == [(0.8, False), (1.8, False), (20.0, True)]
    assert all(r.full_url.startswith("https://api.elevenlabs.io/v1/sound-generation?") for r in wire.requests)

    wire = Wire(b"end-mp3")  # only the missing sound is made
    monkeypatch.setattr(elevenlabs, "_open", wire)
    assert script.main(["--out", str(out)]) == 0 and len(wire.requests) == 1
    assert json.loads((out / "sounds.json").read_text()) == ["chime", "end", "room"]
    wire = Wire(b"chime-again")
    monkeypatch.setattr(elevenlabs, "_open", wire)
    assert script.main(["--out", str(out), "--only", "chime"]) == 0 and len(wire.requests) == 1
    assert (out / "chime.mp3").read_bytes() == b"chime-again"

