"""Every setting: read in one place, checked as it is read, and written down."""

import ast
import re
from dataclasses import FrozenInstanceError, replace
from pathlib import Path

import pytest

import ducklet
from ducklet import llm
from ducklet.__main__ import main
from ducklet.calls import ModelError
from ducklet.config import SettingsError, load_settings, read_env

ROOT = Path(__file__).resolve().parents[1]
SOURCES = sorted((ROOT / "src" / "ducklet").glob("*.py"))


def test_every_setting_is_written_down():
    code = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "src" / "ducklet").glob("*.py"))
    docs = "".join((ROOT / f).read_text(encoding="utf-8") for f in (".env.example", "docs/use.md", "docs/design.md"))
    missing = {n for n in re.findall(r'"(DUCKLET_[A-Z_]+[A-Z])"', code) if n not in docs}
    assert not missing


@pytest.mark.parametrize(
    ("name", "value", "allowed"),
    [
        ("DUCKLET_LLM", "gemni", "gemini, anthropic, openai, claude-cli, mock"),
        ("DUCKLET_THINKING", "lots", "minimal, low, medium, high"),
        ("DUCKLET_GUARD", "off", "script, model"),
        ("DUCKLET_TRACE", "maybe", "1 or 0, or text"),
        ("DUCKLET_KEEP_ALIVE", "sometimes", "1 or 0"),
        ("DUCKLET_KEEP_DAYS", "-3", "a whole number"),
        ("DUCKLET_MAX_CALLS_PER_DAY", "many", "a whole number"),
    ],
)
def test_a_value_that_is_not_allowed_stops_the_start(name, value, allowed, tmp_path, monkeypatch, capsys):
    with pytest.raises(SettingsError) as caught:
        load_settings(tmp_path, {name: value})
    assert name in str(caught.value) and value in str(caught.value) and allowed in str(caught.value)
    monkeypatch.setenv(name, value)
    monkeypatch.chdir(tmp_path)
    assert main(["lessons"]) == 1
    assert name in capsys.readouterr().err


def test_settings_are_read_whatever_their_case_and_empty_ones_are_the_default(tmp_path):
    made = load_settings(tmp_path, {"DUCKLET_LLM": " OpenAI ", "DUCKLET_THINKING": "", "DUCKLET_KEEP_DAYS": "30"})
    assert (made.llm, made.thinking, made.keep_days, made.max_calls_per_day) == ("openai", "low", 30, 0)


def test_only_config_reads_the_environment():
    for path in SOURCES:
        if path.name == "config.py":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Attribute) and node.attr in ("environ", "getenv"):
                raise AssertionError(f"{path.name}:{node.lineno} reads the environment")


def test_a_chosen_service_without_a_key_is_an_error_not_the_built_in_rules(settings):
    from conftest import serving

    settings = replace(settings, llm="anthropic")
    with pytest.raises(ModelError) as caught:
        llm.make_model(settings)
    assert caught.value.code == "no_key"
    with serving(settings) as page:
        status, body = page.post("/sessions", {"lesson": "demo/tea"})
        assert status == 409 and body["code"] == "no_key" and "Anthropic" in body["error"]


def test_the_version_is_the_packages():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert re.search(r'^version = "(.+)"$', text, re.M)[1] == ducklet.__version__


def test_the_page_and_the_server_keep_the_same_limits():
    from ducklet import limits

    text = (ROOT / "src" / "ducklet" / "ui" / "limits.js").read_text(encoding="utf-8")
    shared = {name: int(value) for name, value in re.findall(r"export const ([A-Z_]+) = ([\d_]+);", text)}
    assert set(shared) >= {"MAX_MESSAGE", "MAX_HELP_MESSAGE", "MAX_PLAN", "MAX_CODE", "SHORTEST_PAUSE_MS"}
    assert shared == {name: getattr(limits, name) for name in shared}


def test_an_env_file_that_cannot_be_read_is_reported(tmp_path, capsys):
    assert read_env(tmp_path / ".env") == {} and capsys.readouterr().err == ""  # no file is fine
    (tmp_path / ".env").write_bytes(b"GEMINI_API_KEY=\xff\xfe")
    assert read_env(tmp_path / ".env") == {}
    assert '"code": "env_unreadable"' in capsys.readouterr().err


def test_settings_are_never_changed_in_place(settings):
    with pytest.raises(FrozenInstanceError):
        settings.llm = "gemini"


def test_the_trace_holds_texts_only_when_asked_for(tmp_path):
    for value, wanted in (("", (False, False)), ("0", (False, False)), ("1", (True, False)), ("text", (True, True))):
        made = load_settings(tmp_path, {"DUCKLET_TRACE": value})
        assert (made.trace, made.trace_text) == wanted, value
