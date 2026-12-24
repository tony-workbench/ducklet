"""The AI service settings: the same fields and behaviour as the form they are modelled on."""

import json
import os
import stat
from dataclasses import replace

from conftest import posix_modes

from ducklet.aiservice import MASK, AIService
from ducklet.llm import make_model
from ducklet.secret_box import PREFIX

KEY = "sk-" + "made-up-" * 3 + "1234"  # built at run time: not a real key


class FakeModel:
    def __init__(self, reply):
        self.reply = reply

    def ask_text(self, *args, **kwargs):
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def test_the_key_is_stored_encrypted_and_shown_masked(settings):
    ai = AIService(settings.state_dir)
    assert ai.public_settings()["provider"] == "none" and not ai.saved()
    ai.update_settings(
        {"provider": "anthropic", "base_url": "https://api.anthropic.com", "model": "claude-sonnet-5-5", "api_key": KEY}
    )
    stored = json.loads(ai.path.read_text())
    assert stored["api_key"].startswith(PREFIX) and KEY not in ai.path.read_text()
    assert ai.settings()["api_key"] == KEY
    public = ai.public_settings()
    assert public["api_key"] == MASK + "1234" and KEY not in json.dumps(public)


@posix_modes
def test_the_key_and_the_file_that_opens_it_are_for_their_owner_only(settings):
    ai, opener = AIService(settings.state_dir), settings.state_dir / "secret.key"
    ai.update_settings({"provider": "gemini", "api_key": KEY})
    assert [stat.S_IMODE(os.stat(p).st_mode) for p in (ai.path, opener)] == [0o600, 0o600]
    os.chmod(opener, 0o644)
    assert AIService(settings.state_dir).settings()["api_key"] == KEY
    assert stat.S_IMODE(os.stat(opener).st_mode) == 0o600  # tightened whenever it is opened


def test_a_masked_key_sent_back_keeps_the_saved_one_and_an_empty_one_clears_it(settings):
    ai = AIService(settings.state_dir)
    ai.update_settings({"provider": "gemini", "api_key": KEY})
    ai.update_settings({"model": "gemini-4-hydrogen", "api_key": ai.public_settings()["api_key"]})
    assert ai.settings()["api_key"] == KEY and ai.settings()["model"] == "gemini-4-hydrogen"
    ai.update_settings({"api_key": ""})
    assert ai.settings()["api_key"] == ""


def test_unknown_fields_and_services_are_ignored(settings):
    ai = AIService(settings.state_dir)
    ai.update_settings({"provider": "skynet", "model": 7, "nonsense": "x", "base_url": "  http://127.0.0.1:11434/v1  "})
    s = ai.settings()
    assert s["provider"] == "none" and s["model"] == "default_model" and s["base_url"] == "http://127.0.0.1:11434/v1"
    assert "nonsense" not in s


def test_a_settings_file_copied_without_its_secret_key_carries_no_key(settings, tmp_path):
    ai = AIService(settings.state_dir)
    ai.update_settings({"provider": "gemini", "api_key": KEY})
    other = tmp_path / "elsewhere"
    other.mkdir()
    (other / "ai.json").write_text(ai.path.read_text())
    assert AIService(other).settings()["api_key"] == ""


def test_apply_makes_the_app_use_the_saved_service(settings):
    ai = AIService(settings.state_dir)
    assert ai.apply(settings) is settings and settings.llm == "mock"  # nothing saved: the environment decides
    ai.update_settings(
        {
            "provider": "openai",
            "base_url": "http://127.0.0.1:8089/v1",
            "model": "local-model",
            "system_prefix": "/no_think\n",
        }
    )
    before, settings = settings, ai.apply(settings)
    assert before.llm == "mock"  # a request that is being answered keeps what it started with
    assert (settings.llm, settings.model, settings.fast_model, settings.check_model) == (
        "openai",
        "local-model",
        "local-model",
        "local-model",
    )
    assert settings.system_prefix == "/no_think\n" and settings.key_set() and not settings.has_voice()
    model = make_model(settings)
    assert (
        model.name == "local-model"
        and model.provider.base_url == "http://127.0.0.1:8089/v1"
        and model.provider.system_prefix == "/no_think\n"
    )
    ai.update_settings({"provider": "none"})
    settings = ai.apply(settings)
    assert settings.llm == "mock" and not settings.uses_model


def test_check_connection(settings):
    ai = AIService(settings.state_dir)
    assert ai.check_connection(settings, lambda s: FakeModel('{"ok": true}')) == {
        "ok": False,
        "error": "AI is turned off. Choose an AI service in Settings.",
        "code": "ai_off",
    }
    ai.update_settings({"provider": "gemini", "api_key": KEY})
    settings = ai.apply(settings)
    assert ai.check_connection(settings, lambda s: FakeModel('{"ok": true}'))["ok"] is True
    assert ai.check_connection(settings, lambda s: FakeModel('Sure: { "ok" : true }'))["ok"] is True
    for not_ok in ("OK.", "look, a token", "it is broken"):  # the word alone is not the answer
        assert ai.check_connection(settings, lambda s, word=not_ok: FakeModel(word))["ok"] is False
    bad = ai.check_connection(settings, lambda s: FakeModel("I cannot help with that"))
    assert not bad["ok"] and bad["code"] == "bad_answer" and "cannot help" not in bad["error"]
    failed = ai.check_connection(settings, lambda s: FakeModel(RuntimeError(f"boom {KEY}")))
    assert failed["ok"] is False and "boom" not in failed["error"] and KEY not in failed["error"]


def test_a_saved_key_is_never_carried_to_another_service_or_address(settings):
    import pytest

    ai = AIService(settings.state_dir)
    ai.update_settings({"provider": "gemini", "base_url": "", "model": "gemini-4-hydrogen", "api_key": KEY})
    shown = ai.public_settings()["api_key"]
    for change in (
        {"provider": "openai", "base_url": "https://other.example/v1", "api_key": shown},
        {"provider": "openai", "base_url": "https://other.example/v1"},  # the key field left out
        {"provider": "anthropic", "api_key": shown},
        {"base_url": "https://elsewhere.example/v1", "api_key": shown},
    ):
        with pytest.raises(ValueError, match="Paste the key for this service again"):
            ai.update_settings(change)
        assert ai.settings()["provider"] == "gemini" and ai.settings()["api_key"] == KEY  # nothing was saved
    ai.update_settings(
        {"provider": "openai", "base_url": "http://127.0.0.1:8089/v1", "api_key": ""}
    )  # cleared on purpose: fine
    assert ai.settings()["api_key"] == ""


def test_short_keys_show_dots_only(settings):
    ai = AIService(settings.state_dir)
    ai.update_settings({"provider": "openai", "api_key": "abcd"})
    assert ai.public_settings()["api_key"] == MASK


def test_addresses_that_are_refused(settings):
    import pytest

    from ducklet import providers

    ai = AIService(settings.state_dir)
    for bad in (
        "file:///etc/passwd",
        "ftp://host/v1",
        "javascript:alert(1)",
        "https://user:pw@host.example/v1",
        "https://host.example/v1?api_key=x",
        "https://host.example/v1#frag",
        "http://host.example/v1",
        "http://169.254.169.254/latest",
        "notaurl",
        "https://2852039166/v1",
        "https://0xa9fea9fe/v1",
        "https://evil.example\\.anthropic.com",
        "https://evil.example%2f.anthropic.com",
        "https://api.anthropic.com@evil.example",
        "https://host;x.example/v1",
        "https://ho st.example/v1",
        "https://..example/v1",
    ):
        with pytest.raises(ValueError):
            ai.update_settings({"provider": "openai", "base_url": bad})
    assert not ai.saved()
    for good in (
        "",
        "http://127.0.0.1:8089/v1",
        "http://localhost:11434/v1",
        "http://192.168.1.20:8080/v1",
        "https://api.openai.com/v1",
        "https://API.OpenAI.com:8443/v1",
        "http://[::1]:8089/v1",
    ):
        assert providers.address_problem(good) == ""
    assert providers.is_anthropic("https://api.anthropic.com") and not providers.is_anthropic(
        "https://evil.example/anthropic"
    )
    assert not providers.is_anthropic("https://anthropic.com.evil.example/")


def test_a_custom_address_never_gets_an_anthropic_key(settings):
    import pytest

    from ducklet.llm import ModelError
    from ducklet.providers import AnthropicProvider

    with pytest.raises(ModelError) as caught:
        AnthropicProvider("m", "k", "https://evil.example/anthropic")
    assert caught.value.code == "bad_address"
    ai = AIService(settings.state_dir)
    with pytest.raises(ValueError, match="Anthropic's address"):
        ai.update_settings({"provider": "anthropic", "base_url": "https://evil.example/v1", "api_key": KEY})
    assert not ai.saved()


def test_a_damaged_secret_key_is_reported_in_words(settings):
    import pytest

    settings.state_dir.mkdir(parents=True, exist_ok=True)
    (settings.state_dir / "secret.key").write_bytes(b"")
    with pytest.raises(ValueError, match="secret.key"):
        AIService(settings.state_dir).update_settings({"provider": "gemini", "api_key": KEY})


def test_odd_answers_from_a_service_become_a_plain_error(settings):
    import pytest

    from ducklet.llm import ChatModel, ModelError

    class Odd:
        def __init__(self, fn):
            self.fn = fn

        def complete(self, *a, **k):
            return self.fn()

    def boom(exc):
        def f():
            raise exc

        return f

    for fn in (
        boom(KeyError("choices")),
        boom(AttributeError("x")),
        boom(TypeError("x")),
        boom(ValueError("too large")),
        boom(IndexError()),
    ):
        with pytest.raises(ModelError, match="cannot be read"):
            ChatModel("m", Odd(fn)).ask_text("t", "s", "u")


def test_usage_of_any_shape_is_counted_safely():
    from ducklet.providers import _count

    assert [_count(u, "k") for u in ({"k": 5}, {"k": -3}, {"k": "n/a"}, "n/a", None, {"k": "7"})] == [5, 0, 0, 0, 0, 7]


def test_a_key_from_the_environment_can_be_checked_too(settings, monkeypatch):
    """Nothing was saved on the Settings page: the service of this run is the one that is asked."""
    monkeypatch.setenv("GEMINI_API_KEY", KEY)
    ai = AIService(settings.state_dir)
    assert ai.check_connection(replace(settings, llm="gemini"), lambda s: FakeModel('{"ok": true}'))["ok"] is True
