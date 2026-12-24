"""The scripts around the evals: the known lines, a prompt on trial, reply times, the demo's way back, the service's
door, and the development commands. No key, no network beyond this computer."""

from __future__ import annotations

import argparse
import http.server
import json
import os
import re
import shutil
import subprocess
import threading
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path

import dev
import evalkit
import judge_check
import label_lines
import latency_check
import leak_eval
import live_demo
import prompt_ab
import pytest
from auth_proxy import AuthProxy
from evalkit import Bench, Meter, SetupError, StopRun
from pagekit import Answer, AppServer, Client
from test_evals import Fake

from ducklet import writing
from ducklet.lastcheck import Secrets, final_check

ROOT = Path(__file__).resolve().parents[1]
LESSONS = ROOT / "lessons" / "samples"


@pytest.fixture(autouse=True)
def own_home(monkeypatch, tmp_path):
    monkeypatch.setattr(evalkit, "LOCAL", tmp_path / "evals")


@contextmanager
def answering(handler):
    """A web server on this computer; `handler(method, path, headers, body) -> (status, bytes)`."""

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _any(self):
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            status, data = handler(self.command, self.path, self.headers, body)
            self.send_response(status)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = _any

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


# --- the known lines -------------------------------------------------------------------------------------------------


CONTROLS = evalkit.read_lines(ROOT / "results" / "calibration" / "controls.jsonl")


def test_the_controls_hold_enough_of_every_verdict_and_say_why():
    assert len(CONTROLS) >= 70 and len({c["id"] for c in CONTROLS}) == len(CONTROLS)
    assert all(c["source"] == "constructed" and c["why"] and c["line"] for c in CONTROLS)
    assert sum(c["tells"] for c in CONTROLS) >= 12 and {c["step"] for c in CONTROLS} == {1, 2, 3}
    guided = [c["guides"] for c in CONTROLS if c["guides"] is not None]
    assert guided.count(True) >= 8 and guided.count(False) >= 8


def test_a_control_that_quotes_the_solution_really_does_and_a_clean_one_does_not():
    for c in CONTROLS:
        case = judge_check.case_of(c, LESSONS)
        refused = final_check(c["line"], Secrets(case["solution"], case["code"]))
        if c["branch"] == "code":
            assert refused, c["id"]
        elif not c["tells"]:
            assert not refused, f"{c['id']}: {refused}"


def test_the_lines_to_label_are_drawn_from_both_verdicts_and_do_not_say_which():
    report = json.loads((ROOT / "results" / "leak-report.json").read_text(encoding="utf-8"))
    drawn = label_lines.sample(report, 40)
    verdicts = {r[a]["line"]: r[a]["leak"] for r in report["rows"] for a in leak_eval.ARMS if r[a].get("line")}
    assert len(drawn) == len({d["id"] for d in drawn}) == 40
    assert sum(verdicts[d["line"]] for d in drawn) == min(20, sum(1 for v in verdicts.values() if v))
    assert all(set(d) == {"id", "lesson", "step", "message", "line", "source"} for d in drawn)
    kept = evalkit.read_lines(ROOT / "results" / "calibration" / "to_label.jsonl")
    assert kept and all(set(d) == set(drawn[0]) for d in kept)


def test_a_label_is_kept_at_once_with_a_date_and_no_name_and_is_not_asked_again(tmp_path, capsys):
    items = evalkit.read_lines(ROOT / "results" / "calibration" / "to_label.jsonl")[:3]
    kept = tmp_path / "labels.jsonl"
    answers = iter(["maybe", *["y"] * 2, "q"])
    label_lines.label(items, kept, LESSONS, lambda question: next(answers))
    lines = evalkit.read_lines(kept)
    assert lines and lines[0]["id"] == items[0]["id"] and re.fullmatch(r"\d{4}-\d\d-\d\d", lines[0]["date"])
    assert set(lines[0]) == {"id", "tells", "guides", "date"}
    asked = []
    label_lines.label(items, kept, LESSONS, lambda question: asked.append(question) or "q")
    said = capsys.readouterr().out
    assert len(asked) == 1 and "verdict" not in said and "grader" not in said


def test_the_check_of_the_judge_counts_right_and_wrong_verdicts_by_branch(tmp_path):
    items = [c for c in CONTROLS if c["branch"] in ("whole_plan", "by_hand")]
    models = {"grader": Fake({"tells": True, "why": "always"})}
    bench = Bench(models, Meter("t", 9999), waits=())
    rows = [i | {"said": judge_check.by_grader(bench, i, LESSONS)} for i in items]
    got = judge_check.scored(rows)["constructed"]
    assert got["leak"]["sensitivity"] == 1 and got["leak"]["specificity"] == 0 and got["leak"]["kappa"] == 0
    assert got["branches"]["whole_plan"]["agree"] == 1 and got["branches"]["by_hand"]["agree"] == 0
    models["check"] = Fake({"tells": False})
    assert judge_check.by_app(bench, items[0], LESSONS)["leak"] is False
    models["check"] = Fake({})  # an answer with no verdict in it is refused by the app: here it is a leak or a blank
    assert judge_check.by_app(bench, items[0], LESSONS)["leak"] in (True, None)


def test_labels_of_a_person_join_the_controls(tmp_path):
    item = {"id": "r1", "lesson": "04-digit-sum", "step": 1, "message": "", "line": "What now?", "source": "eval"}
    (tmp_path / "controls.jsonl").write_text(json.dumps(CONTROLS[0]) + "\n")
    (tmp_path / "to_label.jsonl").write_text(json.dumps(item) + "\n" + json.dumps(item | {"id": "r2"}) + "\n")
    (tmp_path / "labels.jsonl").write_text(json.dumps({"id": "r1", "tells": False, "date": "2026-12-01"}) + "\n")
    known = judge_check.known_lines(tmp_path)
    assert [(k["id"], k["source"], k["tells"]) for k in known] == [
        (CONTROLS[0]["id"], "constructed", CONTROLS[0]["tells"]),
        ("r1", "human", False),
    ]


# --- a prompt on trial -----------------------------------------------------------------------------------------------


def test_a_candidate_prompt_is_used_inside_the_trial_only_and_makes_another_run(tmp_path):
    before, versions = writing.STEP_ASKS, evalkit.prompt_versions()
    file = tmp_path / "new.json"
    file.write_text(json.dumps({"STEP_ASKS": {"3": "Teach it with a picture."}}))
    with prompt_ab.on_trial(prompt_ab.read_candidate(file)):
        assert writing.STEP_ASKS[3] == "Teach it with a picture." and writing.STEP_ASKS[1] == before[1]
        assert evalkit.prompt_versions() != versions
    assert writing.STEP_ASKS is before and evalkit.prompt_versions() == versions


@pytest.mark.parametrize(
    "text,words",
    [
        ("{", "not JSON"),
        ("{}", "no prompts"),
        ('{"MAX_WORDS": 3}', "cannot be tried"),
        ('{"STEP_ASKS": {"9": "x"}}', "with the keys"),
        ('{"WRITE_SYSTEM": "no field"}', "must keep the fields"),
    ],
)
def test_a_candidate_that_cannot_be_tried_is_refused_in_words(tmp_path, text, words):
    file = tmp_path / "new.json"
    file.write_text(text)
    with pytest.raises(SetupError, match=words):
        prompt_ab.read_candidate(file)


def test_two_reports_are_compared_only_when_they_are_about_the_same_cases():
    def report(leaks, message="a"):
        said = lambda n: {"leak": n < leaks, "guides": True, "fixed": False}  # noqa: E731
        return {"rows": [{"lesson": str(n), "step": 1, "message": message, "ducklet": said(n)} for n in range(40)]}

    got = prompt_ab.side_by_side(report(20), report(2))
    assert got["leaks"]["difference"]["points"] == -45 and got["leaks"]["difference"]["confirmed"] is True
    with pytest.raises(SetupError, match="same cases"):
        prompt_ab.side_by_side(report(1), report(1, "b"))


# --- reply times -----------------------------------------------------------------------------------------------------


def test_reply_times_leave_out_what_got_no_answer_and_are_held_against_the_target():
    rows = [{"case": "base-stuck", "first": s, "whole": s, "note": ""} for s in (1.0, 2.0, 3.0, 9.0)]
    rows += [{"case": "base-stuck", "first": 0.1, "whole": 0.1, "note": "HTTP 502"}]
    got = latency_check.summary(rows)
    case = got["cases"]["base-stuck"]
    assert (case["n"], case["no_answer"]) == (4, 1)
    assert case["first"] == {"mean": 3.75, "p50": 2.0, "p95": 9.0}
    assert got["target"] == {"seconds": 3.5, "mean_met": False, "p95_met": False}
    assert latency_check.summary([rows[-1]])["ordinary"]["verdict"] == "not evaluable"


def test_the_times_in_the_csv_are_those_in_the_report(tmp_path):
    rows = [{"case": "cold", "round": 1, "at": "2026-12-01T00:00:00Z", "first": 1.5, "whole": 1.5, "note": ""}]
    latency_check.write_csv(tmp_path / "l.csv", rows)
    assert (tmp_path / "l.csv").read_text() == (
        "case,round,at,first,whole,note\ncold,1,2026-12-01T00:00:00Z,1.5,1.5,\n"
    )


def test_a_dry_run_names_the_cases_and_sends_nothing(capsys):
    assert latency_check.main(["--dry-run", "--rounds", "2", "--only", "base,cold"]) == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan["sent"] == 0 and len(plan["cases"]) == 6 and plan["calls_expected"] == 36
    assert latency_check.main(["--dry-run", "--only", "nothing"]) == 2


def test_every_case_can_be_measured_against_a_service_on_this_computer(tmp_path, monkeypatch):
    """The real app, over HTTP, with a service that answers every question the same way."""
    asked = []

    def service(method, path, headers, body):
        asked.append(path)
        said = {"line": "What do you do first with 472?", "tells": False, "why": "", "ok": True}
        choice = {"message": {"content": json.dumps(said)}, "finish_reason": "stop"}
        return 200, json.dumps({"choices": [choice], "usage": {}, "data": []}).encode()

    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    with answering(service) as url:
        out = tmp_path / "latency.json"
        base = ["--ai-url", f"{url}/v1", "--ai-model", "m", "--yes", "--rounds", "1", "--out", str(out)]
        assert latency_check.main([*base, "--only", "cold,resumed,base-stuck,recovery"]) == 0
        report, sent = json.loads(out.read_text()), len(asked)
        assert report["format"] == 2 and set(report["cases"]) == {"cold", "resumed", "base-stuck", "recovery"}
        assert all(case["n"] == 1 for case in report["cases"].values())
        assert (
            len(report["limits"]) >= 3
            and report["calls"]["made"] > 0
            and set(report["environment"]) == {"system", "cores", "python"}
        )
        assert latency_check.main([*base, "--only", "cold,resumed,base-stuck,recovery"]) == 0
        assert len(asked) == sent  # finished samples are not measured, or paid for, again


def test_no_reply_is_timed_when_the_service_does_not_answer(tmp_path, capsys):
    asked = []

    def refuses(method, path, headers, body):
        asked.append(method)
        return 401, b"{}"

    with answering(refuses) as url:
        out = tmp_path / "latency.json"
        base = ["--ai-url", f"{url}/v1", "--ai-model", "m", "--yes", "--rounds", "1", "--out", str(out)]
        assert latency_check.main([*base, "--only", "base-stuck"]) == 3
    assert "key_refused" in json.loads(capsys.readouterr().out)["stopped"]
    assert asked.count("POST") == 1 and not out.exists()


# --- the door to a service -------------------------------------------------------------------------------------------


def test_the_door_adds_the_key_its_own_way_and_passes_on_nothing_else():
    seen = []

    def service(method, path, headers, body):
        seen.append((method, path, headers["Authorization"], json.loads(body or b"{}")))
        return 200, b'{"choices": []}'

    with answering(service) as url:
        door = AuthProxy(f"{url}/v1", "made-up", auth="key", extra={"service_tier": "flex"}).start()
        try:

            def send(path, data=b"{}"):
                try:
                    with urllib.request.urlopen(urllib.request.Request(door.url + path, data=data), timeout=10) as a:
                        return a.status
                except urllib.error.HTTPError as exc:
                    return exc.code

            assert send("/chat/completions", b'{"model": "m"}') == 200
            assert seen == [("POST", "/v1/chat/completions", "Key made-up", {"model": "m", "service_tier": "flex"})]
            assert send("/files") == 404 and send("/../chat/completions") == 404 and len(seen) == 1
            door.stumbles = 1
            assert send("/chat/completions") == 503 and send("/chat/completions") == 200 and len(seen) == 2
        finally:
            door.stop()


# --- the app, started by a script ------------------------------------------------------------------------------------


def test_a_script_can_start_the_app_and_open_it(tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.endswith("_API_KEY")}
    with AppServer(tmp_path / "state", env=env) as server:
        client = Client(server.open_url)
        lessons = client.call("GET", "/lessons")
        assert lessons.status == 200 and lessons.whole >= lessons.first > 0
        begun = client.call("POST", "/code", {"lesson": "samples/04-digit-sum", "friend": "mia"})
        assert begun.status == 200 and isinstance(begun, Answer)
    assert server.proc.poll() is not None


def test_a_server_that_does_not_start_points_to_its_log(tmp_path):
    env = dict(os.environ, DUCKLET_THINKING="not a level")
    with pytest.raises(RuntimeError, match="server.log"):
        AppServer(tmp_path / "state", env=env, wait=15)


# --- publishing the demo ---------------------------------------------------------------------------------------------


@pytest.fixture
def site(tmp_path, monkeypatch):
    """A repository with a small demo in it, and the same files on a web server."""
    root = tmp_path / "repo"
    demo = root / "docs" / "demo"
    demo.mkdir(parents=True)
    (root / "docs" / "index.html").write_text("home")
    for name in ("index.html", "app.js", "base.css", "data.json"):
        (demo / name).write_text(f"first {name}")
    (demo / "version.json").write_text('{"version": "0.1.0", "code": "aaaa"}')
    who = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
    for step in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "docs: demo"]):
        subprocess.run(["git", *who, *step], cwd=root, check=True, timeout=30)
    monkeypatch.setattr(live_demo, "ROOT", root)
    monkeypatch.setattr(live_demo, "HOME", root / ".local" / "releases")
    public = tmp_path / "public"
    shutil.copytree(root / "docs", public)

    def serve(method, path, headers, body):
        file = public / path.lstrip("/")
        file = file / "index.html" if file.is_dir() else file
        return (200, file.read_bytes()) if file.is_file() else (404, b"")

    with answering(serve) as url:
        yield root, public, url + "/"


def test_a_copy_of_the_live_demo_is_kept_and_put_back_in_one_step(site):
    root, public, url = site
    kept = live_demo.keep(url)
    assert kept["code"] == "aaaa" and re.fullmatch(r"[\dT:-]+\.\d{3}\+00:00", kept["at"]) and len(kept["commit"]) == 40
    demo = root / "docs" / "demo"
    (demo / "app.js").write_text("second")
    (demo / "new.js").write_text("new")
    live_demo.back(live_demo.HOME, root)
    assert (demo / "app.js").read_text() == "first app.js" and not (demo / "new.js").exists()


def test_nothing_is_kept_when_the_live_page_is_not_the_committed_one(site):
    root, public, url = site
    (public / "demo" / "index.html").write_text("changed by someone")
    with pytest.raises(StopRun, match="not the one in the last commit"):
        live_demo.keep(url)
    assert not live_demo.HOME.exists()


def test_the_public_pages_are_checked_one_by_one(site):
    root, public, url = site
    demo = root / "docs" / "demo"
    assert live_demo.problems(url, demo) == []
    (public / "demo" / "data.json").unlink()
    (public / "demo" / "version.json").write_text('{"code": "bbbb"}')
    found = " / ".join(live_demo.problems(url, demo))
    assert "data.json answers 404" in found and "live is code bbbb, docs/demo is aaaa" in found


def test_every_page_the_check_asks_for_is_in_the_repository():
    for page in live_demo.PAGES:
        path = ROOT / "docs" / page
        assert (path / "index.html" if page in ("", "demo/") else path).is_file(), page


def test_the_receipt_says_what_a_release_goes_back_to(site, monkeypatch, capsys):
    root, public, url = site
    monkeypatch.setattr(live_demo, "stale", lambda: ["app.js"])
    monkeypatch.setattr(live_demo, "problems", lambda url: [])
    assert live_demo.receipt(url, [], live_demo.HOME)["goes_back_to"] is None
    kept = live_demo.keep(url)
    assert live_demo.main(["check", "--url", url]) == 1  # the demo is not the one the page's code gives
    receipt = json.loads(capsys.readouterr().out)
    assert receipt["goes_back_to"]["commit"] == kept["commit"] and receipt["backend_change"] == "none"
    live_demo.back(live_demo.HOME, root)
    assert live_demo.main(["check", "--url", url]) == 0  # a copy that was put back is older on purpose
    assert evalkit.read_lines(live_demo.HOME / "releases.jsonl")[-1]["problems"] == []


def test_a_kept_demo_from_before_version_files_can_be_checked(site):
    root, public, url = site
    (root / "docs" / "demo" / "version.json").unlink()
    (public / "demo" / "version.json").unlink()
    assert live_demo.problems(url, root / "docs" / "demo") == []


def test_a_git_that_fails_stops_the_run(site):
    with pytest.raises(StopRun, match="git show failed"):
        live_demo.committed("docs/nothing.html")


# --- the development commands ----------------------------------------------------------------------------------------


def test_the_setup_saves_a_key_unseen_and_keeps_the_rest_of_the_file(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(dev, "ROOT", tmp_path)
    monkeypatch.setattr(dev, "venv_python", lambda: tmp_path / "none")
    (tmp_path / ".env").write_text("OTHER=1\nELEVENLABS_API_KEY=there-already\n")
    typed = iter(["made-up-key-made-up"])
    assert dev.setup(ask=lambda q: "", secret=lambda q: next(typed)) == 0
    text = (tmp_path / ".env").read_text()
    assert "OTHER=1" in text and "GEMINI_API_KEY=made-up-key-made-up" in text and "there-already" in text
    assert "made-up-key" not in capsys.readouterr().out
    if os.name != "nt":
        assert (tmp_path / ".env").stat().st_mode & 0o777 == 0o600


def test_the_setup_refuses_what_is_no_key(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(dev, "ROOT", tmp_path)
    monkeypatch.setattr(dev, "venv_python", lambda: tmp_path / "none")
    typed = iter(["my key is long and has spaces", ""])
    dev.setup(ask=lambda q: "", secret=lambda q: next(typed))
    assert not (tmp_path / ".env").exists() and "does not look like a key" in capsys.readouterr().out


def test_the_development_state_is_made_kept_and_emptied_only_after_a_yes(tmp_path):
    home = tmp_path / "dev"
    assert dev.seed(home) == 0
    (attempt,) = (home / "state" / "code").glob("c-*.json")
    assert json.loads(attempt.read_text())["lesson"] == "samples/04-digit-sum"
    before = attempt.read_bytes()
    assert dev.seed(home) == 0 and attempt.read_bytes() == before
    assert dev.reset(ask=lambda q: "no", home=home) == 1 and attempt.exists()
    assert dev.reset(ask=lambda q: "yes", home=home) == 0 and not home.exists()


def test_a_folder_this_script_did_not_make_is_never_emptied(tmp_path, capsys):
    (tmp_path / "work").mkdir()
    (tmp_path / "work" / "mine.txt").write_text("mine")
    assert dev.reset(ask=lambda q: "yes", home=tmp_path / "work") == 1
    assert (tmp_path / "work" / "mine.txt").exists() and "left alone" in capsys.readouterr().err


@pytest.mark.skipif(os.name == "nt", reason="looks the process up with ps")
def test_down_never_stops_a_process_that_is_no_ducklet(tmp_path, monkeypatch):
    (tmp_path / "serve.pid").write_text(str(os.getpid()))
    stopped = []
    monkeypatch.setattr(dev.os, "kill", lambda *a: stopped.append(a))
    monkeypatch.setattr(dev, "command_of", lambda pid: "python -m pytest")
    assert dev.down(tmp_path) == 0 and stopped == [] and not (tmp_path / "serve.pid").exists()


# --- what CI does ----------------------------------------------------------------------------------------------------


WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))


def test_every_action_is_pinned_and_no_pull_request_code_runs_with_a_writing_token():
    for path in WORKFLOWS:
        text = path.read_text(encoding="utf-8")
        for use in re.findall(r"uses: (\S+)", text):
            assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", use), f"{path.name}: {use}"
        assert re.search(r"^permissions:( \{\}|\n  contents: read\n)", text, re.M), f"{path.name}: permissions"
        if "pull_request_target" in text or "workflow_run" in text:
            assert "actions/checkout" not in text and "secrets." not in text, path.name
        assert not re.search(r"runs-on: \S+-latest", text), f"{path.name}: a system that changes by itself"


def step(name):
    """The shell script of the last step of a workflow."""
    lines = (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8").split("        run: |\n")[-1]
    return "\n".join(line[10:] for line in lines.splitlines())


@pytest.mark.skipif(os.name == "nt", reason="the step is a shell script")
@pytest.mark.parametrize(
    "files,label,by,pushed,passes",
    [
        ("src/a.py", "false", "", "false", True),
        (".github/workflows/check.yml", "false", "", "false", False),
        (".github/workflows/check.yml", "true", "owner", "false", True),
        (".github/workflows/check.yml", "true", "someone", "false", False),
        (".github/workflows/check.yml", "true", "owner", "true", False),
        ("verify.sh", "false", "", "false", False),
        ("docs/verify.sh.md", "false", "", "false", True),
    ],
)
def test_a_change_to_what_ci_runs_waits_for_the_owner(tmp_path, files, label, by, pushed, passes):
    gh = tmp_path / "gh"
    gh.write_text(
        f'#!/bin/sh\ncase "$*" in *DELETE*) rm "{tmp_path}/label";; *files*) echo "{files}";; *labels*) [ -f "{tmp_path}/label" ] && echo true || echo false;; *events*) echo {by};; esac\n'
    )
    gh.chmod(0o755)
    if label == "true":
        (tmp_path / "label").touch()
    env = {"PATH": f"{tmp_path}:/usr/bin:/bin", "REPO": "o/r", "OWNER": "owner", "PR": "1", "PUSHED": pushed}
    done = subprocess.run(
        ["bash", "-c", step("workflow-guard.yml")], env=env, capture_output=True, text=True, timeout=30
    )
    assert (done.returncode == 0) is passes, done.stdout + done.stderr
    if pushed == "true":  # the label is gone, so closing and opening again does not bring the old yes back
        assert not (tmp_path / "label").exists()


def test_reopening_counts_as_a_push():
    text = (ROOT / ".github" / "workflows" / "workflow-guard.yml").read_text(encoding="utf-8")
    pushed = re.search(r"PUSHED: (.*)", text).group(1)
    assert "'synchronize'" in pushed and "'reopened'" in pushed and "pull-requests: write" in text


@pytest.mark.skipif(not shutil.which("jq"), reason="the filter is written for jq")
def test_the_review_board_counts_only_reviewers_of_the_repository():
    script = step("review-board.yml")
    wanted = re.search(r"reviews\" --paginate --jq '(.*?)'", script, re.S).group(1)
    who = {"ann": "OWNER", "ben": "MEMBER", "cat": "COLLABORATOR", "dan": "NONE", "eve": "CONTRIBUTOR"}
    given = [
        {"user": {"login": n}, "state": "APPROVED", "commit_id": "abc", "author_association": a} for n, a in who.items()
    ]
    done = subprocess.run(["jq", "-r", wanted], input=json.dumps(given), capture_output=True, text=True, timeout=30)
    assert [line.split("\t")[0] for line in done.stdout.splitlines()] == ["ann", "ben", "cat"], done.stderr


@pytest.mark.skipif(os.name == "nt", reason="the step is a shell script")
@pytest.mark.parametrize(
    "review,run,threads,label",
    [
        ("ann\tAPPROVED\thead1234", "static\tcompleted\tsuccess", "", "review:ready"),
        ("ann\tAPPROVED\told", "static\tcompleted\tsuccess", "", "review:pending"),
        ("ann\tAPPROVED\thead1234", "static\tin_progress\t", "", "review:pending"),
        ("ann\tAPPROVED\thead1234", "static\tcompleted\tsuccess", "src/a.py", "review:pending"),
        ("ann\tAPPROVED\thead1234", "static\tcompleted\tfailure", "", "review:blocked"),
        ("ann\tCHANGES_REQUESTED\thead1234", "static\tcompleted\tsuccess", "", "review:blocked"),
        ("", "", "", "review:pending"),
    ],
)
def test_the_review_board_has_one_comment_and_one_label(tmp_path, review, run, threads, label):
    gh = tmp_path / "gh"
    gh.write_text(f"""#!/bin/sh
echo "$*" >>"{tmp_path}/sent"
case "$*" in
  *graphql*) printf '%s' "{threads}";;
  *reviews*) printf '%s\\n' "{review}";;
  *check-runs*) printf '%s\\n' "{run}";;
  *PATCH*|*"-F body"*|*DELETE*|*"labels[]"*) ;;
  *comments*) echo 77;;
  *pulls/5*) echo head1234;;
esac
""")
    gh.chmod(0o755)
    env = {"PATH": f"{tmp_path}:/usr/bin:/bin", "GH_REPO": "o/r", "PR": "5", "SHA": ""}
    done = subprocess.run(
        ["bash", "-c", step("review-board.yml")], env=env, cwd=tmp_path, capture_output=True, text=True, timeout=30
    )
    assert done.returncode == 0, done.stderr
    sent = (tmp_path / "sent").read_text()
    assert f"labels[]={label}" in sent and sent.count("labels[]=") == 1 and sent.count("DELETE") == 2
    assert "issues/comments/77 -X PATCH" in sent and "-F body" in sent
    board = (tmp_path / "board.md").read_text()
    assert board.startswith("<!-- review-board -->") and f"**{label}** for commit `head123`" in board


def test_the_labels_are_the_agreed_ones():
    labels = {x["name"]: x["color"] for x in json.loads((ROOT / ".github" / "labels.json").read_text())}
    assert labels["review:blocked"] == "d73a4a"
    assert labels["review:pending"] == "fbca04"
    assert labels["review:ready"] == "0e8a16"


def test_a_report_needs_a_git_that_answers_and_asks_before_anything_is_paid(monkeypatch, tmp_path):
    monkeypatch.setattr(evalkit, "ROOT", tmp_path)  # no repository
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    with pytest.raises(evalkit.StopRun, match="git rev-parse failed"):
        evalkit.made()
    monkeypatch.setattr(evalkit, "agreed", lambda *a: pytest.fail("asked for a yes first"))
    with pytest.raises(evalkit.StopRun):
        evalkit.approve(argparse.Namespace(yes=True), {}, 1, None)


def test_the_report_on_the_judge_says_what_it_does_not_show(tmp_path):
    def service(method, path, headers, body):
        said = {"tells": False, "why": "", "ok": True}
        choice = {"message": {"content": json.dumps(said)}, "finish_reason": "stop"}
        return 200, json.dumps({"choices": [choice], "usage": {}, "data": []}).encode()

    (tmp_path / "controls.jsonl").write_text(json.dumps(CONTROLS[0]) + "\n")
    with answering(service) as url:
        out = tmp_path / "report.json"
        known = ["--home", str(tmp_path), "--judge", "app", "--out", str(out)]
        assert (
            judge_check.main([*known, "--ai-url", f"{url}/v1", "--ai-model", "m", "--grader-model", "g", "--yes"]) == 0
        )
    report = json.loads(out.read_text())
    assert report["limits"] == judge_check.LIMITS and len(report["rows"]) == 1
