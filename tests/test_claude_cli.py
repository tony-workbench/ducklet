"""Claude through the program the learner is signed in to. A small stand-in program answers here: it writes down how it
was started and says what the test asks for."""

import json
import os
import sys
import threading
import time
from dataclasses import replace
from datetime import date

import pytest

from ducklet import claude_cli
from ducklet.aiservice import AIService
from ducklet.app import App
from ducklet.calls import NEEDS_YOU, WORDS, Budget, ModelError, within
from ducklet.config import CLAUDE_MODEL, load_settings
from ducklet.llm import make_model

STAND_IN = """
import json, os, pathlib, subprocess, sys, time
home = pathlib.Path(__file__).parent
args = sys.argv[1:]
told = pathlib.Path(args[args.index("--system-prompt-file") + 1])
said = sys.stdin.buffer.read().decode()
row = {"args": args, "env": dict(os.environ), "cwd": os.getcwd(), "files": os.listdir("."),
       "system": told.read_text(encoding="utf-8"), "user": said}
with open(home / "seen.jsonl", "a") as book:
    book.write(json.dumps(row) + "\\n")
plan = json.loads((home / "plan.json").read_text())
if plan.get("sleep"):
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    (home / "child").write_text(str(child.pid))
    time.sleep(plan["sleep"])
print("[claude-code:unrecognized_model] {}")
print(json.dumps({"type": "result"} | plan["result"]) if "result" in plan else plan.get("raw", ""))
sys.exit(plan.get("exit", 0))
"""
GOOD = {
    "is_error": False,
    "result": '{"line": "Hi"}',
    "stop_reason": "end_turn",
    "usage": {"input_tokens": 5, "cache_read_input_tokens": 7, "cache_creation_input_tokens": 3, "output_tokens": 2},
}


class Program:
    def __init__(self, home):
        self.home = home

    def says(self, result=None, **plan):
        plan |= {"result": GOOD | (result or {})} if "raw" not in plan else {}
        (self.home / "plan.json").write_text(json.dumps(plan))

    @property
    def seen(self):
        book = self.home / "seen.jsonl"
        return [json.loads(line) for line in book.read_text().splitlines()] if book.exists() else []


@pytest.fixture
def program(tmp_path, monkeypatch):
    home = tmp_path / "bin"
    home.mkdir()
    (home / "stand_in.py").write_text(STAND_IN, encoding="utf-8")
    if os.name == "nt":
        (home / "claude.cmd").write_text(f'@"{sys.executable}" "{home / "stand_in.py"}" %*\n')
    else:
        (home / "claude").write_text(f'#!/bin/sh\nexec "{sys.executable}" "{home / "stand_in.py"}" "$@"\n')
        (home / "claude").chmod(0o755)
    monkeypatch.setenv("PATH", str(home) + os.pathsep + os.environ["PATH"])
    out = Program(home)
    out.says()
    return out


@pytest.fixture
def no_program(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))


def ask(**more):
    return claude_cli.ClaudeProgram(CLAUDE_MODEL, **more).complete("Be Mia.", "SECRET-WORDS")


def code_of(work):
    with pytest.raises(ModelError) as caught:
        work()
    return caught.value.code


def test_one_question_is_one_start_without_tools_settings_or_a_session(program, monkeypatch):
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "GEMINI_API_KEY", "SOMETHING"):
        monkeypatch.setenv(name, "made-up")
    reply = ask()
    assert (reply.text, reply.input, reply.output, reply.cached, reply.cut) == ('{"line": "Hi"}', 15, 2, 7, False)
    (seen,) = program.seen
    args = seen["args"]
    assert args[args.index("--tools") + 1] == "" and args[args.index("--setting-sources") + 1] == ""
    assert args[args.index("--model") + 1] == CLAUDE_MODEL
    assert {"-p", "--strict-mcp-config", "--no-session-persistence", "--disable-slash-commands"} <= set(args)
    assert not any("SECRET-WORDS" in a or "Be Mia" in a for a in args)
    assert seen["user"] == "SECRET-WORDS" and seen["system"].startswith("Be Mia.")
    assert seen["files"] == [] and not os.path.exists(seen["cwd"])  # an empty folder, gone afterwards
    assert not [name for name in seen["env"] if name.startswith("ANTHROPIC") or "KEY" in name or name == "SOMETHING"]


@pytest.mark.parametrize(
    ("result", "code"),
    [
        ({"is_error": True, "result": "Not logged in · Please run /login"}, "signed_out"),
        ({"is_error": True, "result": "Invalid", "api_error_status": 401}, "signed_out"),
        ({"is_error": True, "result": "You've hit your limit · resets 3pm", "api_error_status": 429}, "usage_limit"),
        ({"is_error": True, "result": "Claude usage limit reached"}, "usage_limit"),
        ({"is_error": True, "result": "There is no such model", "api_error_status": 404}, "no_model"),
        ({"is_error": True, "result": "odd"}, "bad_answer"),
        ({"stop_reason": "refusal"}, "bad_answer"),
    ],
)
def test_what_went_wrong_has_a_code_and_is_not_asked_again(program, result, code):
    program.says(result, exit=1 if result.get("is_error") else 0)
    assert code_of(ask) == code and len(program.seen) == 1


def test_a_busy_service_is_asked_again_within_the_budget(program):
    program.says({"is_error": True, "result": "Overloaded", "api_error_status": 529}, exit=1)
    assert code_of(ask) == "busy" and len(program.seen) == Budget().attempts


@pytest.mark.parametrize("raw", ["", "not json", '{"type": "other"}'])
def test_output_without_a_result_is_a_bad_answer(program, raw):
    program.says(raw=raw)
    assert code_of(ask) == "bad_answer"


def test_a_missing_program_is_said_and_nothing_is_offered(no_program, settings):
    assert code_of(ask) == "no_program"
    assert "claude-cli" not in AIService(settings.state_dir).public_settings()["offered"]


PROGRAM_SECONDS = 60  # how long the program would go on by itself


def alive(pid):
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


@pytest.mark.skipif(os.name == "nt", reason="looks for the process with a signal")
@pytest.mark.parametrize("how", ["stop", "time"])
def test_a_stopped_or_late_call_ends_the_program_and_what_it_started(program, how):
    program.says(sleep=PROGRAM_SECONDS)
    budget, child, began = Budget(attempts=1), program.home / "child", time.monotonic()
    if how == "stop":

        def stop():
            while not child.exists() or not child.read_text():
                time.sleep(0.02)
            budget.stop()

        threading.Thread(target=stop, daemon=True).start()
    with within(budget):
        assert code_of(lambda: ask(timeout=20 if how == "stop" else 3)) == {"stop": "stopped", "time": "timeout"}[how]
    assert time.monotonic() - began < PROGRAM_SECONDS  # it did not wait for the program
    if child.exists():
        end = time.monotonic() + 30
        while alive(int(child.read_text())) and time.monotonic() < end:
            time.sleep(0.05)
        assert not alive(int(child.read_text()))


def test_a_stopped_call_comes_back_at_once_on_every_system(program):
    program.says(sleep=PROGRAM_SECONDS)
    budget, began = Budget(), time.monotonic()
    timer = threading.Timer(1.0, budget.stop)
    timer.start()
    with within(budget):
        assert code_of(ask) == "stopped"
    assert time.monotonic() - began < PROGRAM_SECONDS  # it did not wait for the program


def test_a_call_that_finds_no_turn_gives_up_in_its_time(program, monkeypatch):
    monkeypatch.setattr(claude_cli, "RUNNING", threading.BoundedSemaphore(1))
    with claude_cli.RUNNING, within(Budget(attempts=1)):
        assert code_of(lambda: ask(timeout=0.2)) == "busy"
    assert program.seen == []


def test_a_model_name_cannot_carry_an_option(program, settings):
    for name in ("--dangerously-skip-permissions", "a b", "x;y", "", "a\nb"):
        assert code_of(lambda n=name: claude_cli.ClaudeProgram(n)) == "no_model"
    ai = AIService(settings.state_dir)
    with pytest.raises(ValueError, match="name of a Claude model"):
        ai.update_settings({"provider": "claude-cli", "model": "--mcp-config=x"})


@pytest.mark.parametrize(
    "text",
    ["see @/etc/hosts", "see @~/notes.txt", "see @../../x", "see @a/b.txt", 'see @"/a b/c"', "see @'x y'", "@C:\\x\\y",
     "# @/etc/hosts", "(@/etc/hosts)", "see @./x", "see @..", "a@/b", "@server:thing", "@</etc/hosts>"],
)  # fmt: skip
def test_no_text_names_a_file_to_the_program(program, text):
    """The program attaches a file that stands after an "@", tools or not. Learner text, code and lessons all come
    through here."""
    claude_cli.ClaudeProgram(CLAUDE_MODEL).complete("Be Mia.", f"<learner_text>\n{text}\n</learner_text>")
    (seen,) = program.seen
    assert "@ " in seen["user"] and seen["user"].replace("@ ", "@") == f"<learner_text>\n{text}\n</learner_text>"
    assert seen["env"]["CLAUDE_CODE_DISABLE_ATTACHMENTS"] == seen["env"]["CLAUDE_CODE_DISABLE_FILE_MENTIONS"] == "1"


@pytest.mark.parametrize("text", ["@property", "@app.get", "a @ b", "x @= y", "m@n", "@functools.lru_cache(maxsize=1)"])
def test_code_with_an_at_sign_stays_as_it_is(text):
    assert claude_cli.as_words(f"class A:\n    {text}\n") == f"class A:\n    {text}\n"


@pytest.mark.parametrize("text", ["/context", "  /add-dir x", "!ls", "# remember this"])
def test_a_text_is_never_a_command_of_the_program(text):
    assert claude_cli.as_words(text) == f"The text:\n{text}"


def test_what_the_program_adds_by_itself_is_never_said(program):
    today = date.today()
    for said in ("Write to a.b@example.com!", "I am in /tmp/duck-claude-x1/empty", f"It is {today:%B} {today.day}."):
        program.says({"result": said})
        assert code_of(ask) == "bad_answer"
    program.says({"result": "You wrote A.b@example.com there."})
    assert claude_cli.ClaudeProgram(CLAUDE_MODEL).complete("Be Mia.", "mail = 'a.b@example.com'").text


def test_choosing_it_needs_no_key_and_drops_the_address_and_key_of_before(program, settings):
    ai = AIService(settings.state_dir)
    ai.update_settings({"provider": "anthropic", "base_url": "https://api.anthropic.com", "api_key": "made-up-1234"})
    ai.update_settings({"provider": "claude-cli", "base_url": "https://x.example", "model": "", "api_key": "k"})
    saved = ai.settings()
    assert (saved["base_url"], saved["api_key"], saved["model"]) == ("", "", CLAUDE_MODEL)
    now = ai.apply(settings)
    assert now.llm == "claude-cli" and now.uses_model and now.key_set()
    assert "claude-cli" in ai.public_settings()["offered"]


def test_the_environment_can_choose_it_and_every_role_is_sonnet(program, tmp_path):
    settings = load_settings(tmp_path, env={"DUCKLET_LLM": "claude-cli"})
    assert {settings.model, settings.fast_model, settings.check_model, settings.auditor_model} == {CLAUDE_MODEL}
    assert load_settings(tmp_path, env={"DUCKLET_LLM": "anthropic"}).model == CLAUDE_MODEL
    assert make_model(settings).ask_json("t", "Be Mia.", "Hello") == {"line": "Hi"}


@pytest.mark.parametrize("code", ["no_program", "signed_out", "usage_limit"])
def test_what_only_the_learner_can_change_has_words(code):
    assert code in NEEDS_YOU and len(WORDS[code]) > 40


def test_the_friend_goes_on_with_a_fixed_line_and_the_page_says_why(program, settings):
    wrong = "def average(nums):\n    return 0"
    app = App(
        replace(settings, llm="claude-cli", model=CLAUDE_MODEL, fast_model=CLAUDE_MODEL, check_model=CLAUDE_MODEL)
    )
    cid = app.code_start({"lesson": "code/average", "friend": "mia"})[1]["id"]
    app.code_run(cid, {"code": wrong})
    program.says({"is_error": True, "result": "You've hit your limit"}, exit=1)
    status, answer = app.code_help(cid, {"code": wrong, "message": "I'm stuck"})
    assert status == 200 and answer["fixed"] and answer["text"]
    assert answer["trouble"] == WORDS["usage_limit"]
    status, answer = app.code_plan(cid, {"plan": "add them up and divide"})
    assert (status, answer["code"], answer["error"]) == (503, "usage_limit", WORDS["usage_limit"])
