"""No check and no script may be heard on the computer it runs on, or listen there: one function opens every browser."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

sys.path.insert(0, str(ROOT / "tests" / "ui"))

import pagekit  # noqa: E402
import ui_media  # noqa: E402


class Context:
    def __init__(self, scripts: list[str]) -> None:
        self.add_init_script = scripts.append

    def new_page(self):
        return "page"


class Engine:
    """Stands in for Playwright: it keeps what it is asked for."""

    def __init__(self) -> None:
        self.asked: dict = {}
        self.scripts: list[str] = []
        self.chromium = self.webkit = self

    def launch(self, **options):
        self.asked = options
        return self

    def new_context(self, **_options):
        return Context(self.scripts)


def test_only_pagekit_opens_a_browser():
    files = [p for folder in ("scripts", "tests") for p in (ROOT / folder).rglob("*.py")]
    words = (".laun" + "ch(", "launch_persis" + "tent", "connect_over" + "_cdp")
    found = [p.name for p in files if any(word in p.read_text(encoding="utf-8") for word in words)]
    assert found == ["pagekit.py"]


@pytest.mark.parametrize("name", ["chromium", "webkit"])
def test_every_page_gets_the_stand_in(name):
    engine = Engine()
    browser = pagekit.open_browser(engine, name)
    browser.new_context()
    assert browser.new_page() == "page"
    assert len(engine.scripts) == 2 and all("fakeMicrophone" in script for script in engine.scripts)
    assert ("--disable-audio-output" in engine.asked["args"]) == (name == "chromium")


def test_the_rule_for_sound_before_a_press_is_kept():
    engine = Engine()
    pagekit.open_browser(engine, flags=(pagekit.SOUND_BEFORE_A_PRESS,)).new_context()
    assert "NO_PRESS_NEEDED = true" in engine.scripts[0]


def test_real_sound_is_refused_on_a_computer_that_can_play_it(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    with pytest.raises(SystemExit):
        pagekit.open_browser(Engine(), "webkit", real_sound=True)
    with pytest.raises(ValueError):
        pagekit.open_browser(Engine(), "webkit", stand_in=False)


@pytest.mark.parametrize(
    ("names", "card"),
    [(None, False), (("seq", "timer"), False), (("seq", "timer", "controlC0", "pcmC0D0p"), True)],
)
def test_linux_has_a_sound_card_only_with_something_to_play_on(monkeypatch, tmp_path, names, card):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(pagekit, "SOUND_DEVICES", tmp_path / "snd")
    if names is not None:
        (tmp_path / "snd").mkdir()
    for name in names or ():
        (tmp_path / "snd" / name).touch()
    engine = Engine()
    if card:
        with pytest.raises(SystemExit):
            pagekit.open_browser(engine, "webkit", real_sound=True)
        return
    pagekit.open_browser(engine, "webkit", real_sound=True).new_context()
    assert engine.scripts == []


def test_github_checks_the_real_sound():
    steps = (ROOT / ".github" / "workflows" / "check.yml").read_text(encoding="utf-8").splitlines()
    pages = [line for line in steps if "tests/ui/check_" in line]
    assert len(pages) == 3 and all("--real-sound" in line for line in pages), pages


def test_the_recordings_of_every_friend_are_decoded():
    folders = {path.parent.name for path in ui_media.media_files(ROOT) if "audio" in path.parts}
    assert folders >= {"leo", "rin", "kai", "roxy", "mia"}


def test_a_missing_ffmpeg_is_said_and_is_a_fault_where_it_is_needed(monkeypatch, capsys):
    monkeypatch.setattr(ui_media.shutil, "which", lambda _name: None)
    assert ui_media.check_media(ROOT) == []
    assert "ffmpeg is not installed" in capsys.readouterr().out
    assert "ffmpeg is not installed" in ui_media.check_media(ROOT, needed=True)[0]


def test_a_clip_is_converted_once_and_two_checks_at_once_do_not_spoil_it(monkeypatch, tmp_path):
    written: list[Path] = []

    def convert(command, **_options):
        written.append(Path(command[-1]))
        written[-1].write_bytes(b"clip")

    monkeypatch.setattr(pagekit.subprocess, "run", convert)
    monkeypatch.setattr(pagekit.shutil, "which", lambda _name: "ffmpeg")
    source = tmp_path / "mia" / "wave.mp4"
    source.parent.mkdir()
    source.write_bytes(b"first")
    kept = tmp_path / "kept"
    first = pagekit.Clips(kept, tmp_path).webm("mia/wave.mp4")
    assert pagekit.Clips(kept, tmp_path).webm("mia/wave.mp4") == first and len(written) == 1  # another run
    source.write_bytes(b"second")
    assert pagekit.Clips(kept, tmp_path).webm("mia/wave.mp4") != first and len(written) == 2  # another clip
    monkeypatch.setattr(pagekit.os, "getpid", lambda: 11)
    pagekit.Clips(tmp_path / "other", tmp_path).webm("mia/wave.mp4")
    assert ".11.part" in written[-1].name and len(list(kept.iterdir())) == 2
