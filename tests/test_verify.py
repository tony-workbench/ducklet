"""verify.sh's checks block on bad input and pass on good, each with its exit code and its words; so does the commit
hook. Everything runs in a temporary folder or a temporary git repository."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import latency_check
import pytest
from test_scripts import answering

ROOT = Path(__file__).resolve().parents[1]
CHECKS = ROOT / "scripts" / "checks"
DOCS = ("README.md", "docs/steps.md", "docs/testing.md")
FIX = "fix: count the last digit\n\nBug-Case: test_digits\nQA-Pending: none\nIndependent-Review: none, one line\n"


def check(name, root, env=None):
    done = subprocess.run(
        [sys.executable, str(CHECKS / f"check_{name}.py"), "--root", str(root)],
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
    )
    return done.returncode, done.stdout + done.stderr


def git(root, *args):
    who = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
    return subprocess.run(["git", *who, *args], cwd=root, capture_output=True, text=True, timeout=60)


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    assert git(root, "init", "-q").returncode == 0
    return root


# --- keys ------------------------------------------------------------------------------------------------------------


def test_a_planted_key_is_found_and_never_repeated(repo):
    (repo / "notes.md").write_text("all is well\n")
    assert check("keys", repo) == (0, "ok\n")
    planted = "AIza" + "x" * 35
    (repo / "notes.md").write_text(f"one\nkey = {planted}\n")
    code, said = check("keys", repo)
    assert code == 1 and "notes.md:2: Google API key" in said and planted not in said


@pytest.mark.parametrize(
    "line,kind",
    [
        ("sk-ant-" + "a" * 24, "Anthropic API key"),
        ("sk-proj-" + "a" * 24, "OpenAI API key"),
        ("sk_" + "0a" * 20, "ElevenLabs API key"),
        ("ghp_" + "a" * 36, "GitHub token"),
        ("-----BEGIN " + "RSA PRIVATE KEY-----", "private key block"),
        ("/Use" + "rs/someone/file", "home folder"),
        ("mail someone@" + "company.io", "an email address"),
    ],
)
def test_every_kind_of_secret_is_found(repo, line, kind):
    (repo / "a.txt").write_text(line)
    code, said = check("keys", repo)
    assert code == 1 and f"a.txt:1: {kind}" in said


def test_no_files_to_look_at_is_a_failure_and_so_is_no_repository(repo, tmp_path):
    code, said = check("keys", repo)
    assert code == 1 and "git lists no files" in said
    outside = tmp_path / "outside"
    outside.mkdir()
    assert check("keys", outside)[0] == 1


def test_a_key_in_a_file_that_is_no_text_or_not_added_yet_is_found_too(repo):
    (repo / "raw.bin").write_bytes(b"\xff\xfe" + b"AIza" + b"y" * 35)
    assert "raw.bin:1: Google API key" in check("keys", repo)[1]


# --- numbers ---------------------------------------------------------------------------------------------------------


@pytest.fixture
def published(tmp_path):
    root = tmp_path / "published"
    shutil.copytree(ROOT / "results", root / "results")
    (root / "docs").mkdir()
    for name in DOCS:
        shutil.copyfile(ROOT / name, root / name)
    return root


def edit(path, change):
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data), encoding="utf-8")


def test_the_published_numbers_pass(published):
    assert check("numbers", published) == (0, "ok\n")


def test_a_wrong_number_in_the_readme_blocks(published):
    leak = json.loads((published / "results" / "claude" / "leak-report.json").read_text())
    good = f"{leak['guides']['ducklet']} of "
    readme = published / "README.md"
    readme.write_text(readme.read_text(encoding="utf-8").replace(good, "7 of "), encoding="utf-8")
    code, said = check("numbers", published)
    assert code == 1 and f"README.md does not say '{good}" in said


@pytest.mark.parametrize(
    "name,change,words",
    [
        ("leak", lambda d: d["leaks"].update(ducklet=3), "leak-report.json: 'leaks' is"),
        ("leak", lambda d: d["rows"].pop(), "leak-report.json: 'cases' is"),
        ("leak", lambda d: d.update(rows=[]), "leak-report.json has no rows"),
        ("persona", lambda d: d.update(right=100), "persona-report.json: 'right' is 100"),
        ("persona", lambda d: d["rows"].append(d["rows"][0]), "persona-report.json: 'moments' is"),
    ],
)
def test_a_total_that_its_rows_do_not_give_blocks(published, name, change, words):
    edit(published / "results" / f"{name}-report.json", change)
    code, said = check("numbers", published)
    assert code == 1 and words in said


def test_a_new_report_must_say_when_and_with_what_it_was_made(published):
    def strip(data):
        data["format"] = 2
        data.pop("made", None)

    edit(published / "results" / "persona-report.json", strip)
    code, said = check("numbers", published)
    assert code == 1 and "persona-report.json does not say 'made'" in said


def test_a_total_of_the_grader_that_its_lines_do_not_give_blocks(published):
    report = published / "results" / "calibration" / "judge-report.json"
    edit(report, lambda d: d["constructed"]["leak"].update(n=9999))
    code, said = check("numbers", published)
    assert code == 1 and "judge-report.json: 'constructed' is" in said
    shutil.copyfile(ROOT / "results" / "calibration" / "judge-report.json", report)
    edit(report, lambda d: d["persona"].update(sets=9999))
    code, said = check("numbers", published)
    assert code == 1 and "judge-report.json: 'persona' does not follow from its rows" in said


def test_reply_times_that_differ_from_their_table_block(published):
    rows = [{"case": "base-stuck", "round": n, "at": "x", "first": 1.5, "whole": 2.0, "note": ""} for n in (1, 2)]
    path = published / "results" / "latency.json"
    path.write_text(json.dumps({"rows": rows, **latency_check.summary(rows)}))
    latency_check.write_csv(path.with_suffix(".csv"), rows)
    assert "latency" not in check("numbers", published)[1]
    latency_check.write_csv(path.with_suffix(".csv"), rows[:1])
    code, said = check("numbers", published)
    assert code == 1 and "latency.csv does not hold the rows of latency.json" in said
    edit(path, lambda d: d["ordinary"].update(n=7))
    code, said = check("numbers", published)
    assert code == 1 and "latency.json: 'ordinary' is" in said


@pytest.mark.parametrize(
    "change,words",
    [
        (lambda d: d["models"].update(friend="gemini-4-hydrogen"), "holds another model"),
        (lambda d: d["models"].update(grader=d["models"]["friend"]), "does not say that the model graded itself"),
        (lambda d: d["leaks"].update(ducklet=3), "'leaks' is"),
    ],
)
def test_claudes_numbers_stay_apart_and_say_who_graded(published, change, words):
    edit(published / "results" / "claude" / "friends-report.json", change)
    code, said = check("numbers", published)
    assert code == 1 and words in said


def test_a_missing_report_blocks(published):
    (published / "results" / "leak-report.json").unlink()
    code, said = check("numbers", published)
    assert code == 1 and "could not run" in said


# --- the other checks ------------------------------------------------------------------------------------------------


def test_another_name_or_version_blocks(tmp_path):
    (tmp_path / "src" / "ducklet").mkdir(parents=True)
    for name in ("pyproject.toml", "src/ducklet/__init__.py"):
        shutil.copyfile(ROOT / name, tmp_path / name)
    assert check("name", tmp_path) == (0, "ok\n")
    project = tmp_path / "pyproject.toml"
    project.write_text(project.read_text().replace('name = "ducklet"', 'name = "other"'))
    (tmp_path / "src" / "ducklet" / "__init__.py").write_text('__version__ = "9.9.9"\n')
    code, said = check("name", tmp_path)
    assert code == 1 and "not named ducklet" in said and "same version" in said


def test_a_missing_sample_problem_blocks(tmp_path):
    (tmp_path / "src").symlink_to(ROOT / "src")
    shutil.copytree(ROOT / "lessons" / "samples", tmp_path / "lessons" / "samples")
    assert check("samples", tmp_path) == (0, "ok\n")
    (tmp_path / "lessons" / "samples" / "04-digit-sum.md").unlink()
    code, said = check("samples", tmp_path)
    assert code == 1 and "9 sample problems are listed, not 10" in said


def test_a_script_that_cannot_be_read_blocks(tmp_path):
    (tmp_path / "scripts").mkdir()
    (tmp_path / "verify.sh").write_text("echo ok\n")
    code, said = check("scripts", tmp_path)
    assert code == 1 and "no scripts" in said
    (tmp_path / "scripts" / "a.py").write_text('"""Fine."""\n')
    assert check("scripts", tmp_path) == (0, "ok\n")
    (tmp_path / "scripts" / "a.py").write_text("def broken(:\n")
    (tmp_path / "verify.sh").write_text("if then\n")
    code, said = check("scripts", tmp_path)
    assert code == 1 and "a.py:1:" in said and "verify.sh:" in said


def test_a_script_that_needs_an_optional_package_for_help_blocks(tmp_path):
    """Also here, where the package may be installed: a reader who followed the README does not have it."""
    (tmp_path / "scripts").mkdir()
    (tmp_path / "verify.sh").write_text("echo ok\n")
    script = tmp_path / "scripts" / "film.py"
    asks = "import argparse\ndef main():\n    argparse.ArgumentParser().parse_args()\n"
    script.write_text(f'"""Films."""\nimport playwright\n{asks}main()\n')
    code, said = check("scripts", tmp_path)
    assert code == 1 and "film.py --help ends with 1" in said and "playwright is not installed" in said
    script.write_text(f'"""Films."""\n{asks}    import playwright\nmain()\n')
    assert check("scripts", tmp_path) == (0, "ok\n")


def test_an_app_that_does_not_start_or_does_not_serve_blocks(tmp_path, monkeypatch):
    assert check("serves", ROOT) == (0, "ok\n")
    code, said = check("serves", ROOT, dict(os.environ, DUCKLET_THINKING="not a level"))
    assert code == 1 and "could not run" in said and "did not start" in said

    def odd(method, path, headers, body):
        return (500, b"{}") if path.endswith("/lessons") else (200, b"another page")

    class Other:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    monkeypatch.syspath_prepend(str(CHECKS))
    import check_serves

    with answering(odd) as url:
        Other.url = Other.open_url = f"{url}/"
        monkeypatch.setattr(check_serves, "AppServer", Other)
        wrong = check_serves.check(ROOT)
    assert wrong == ["the page has no Ducklet in it", "the API answers 500 to the list of problems"]


def test_a_stale_demo_blocks(tmp_path, monkeypatch, capsys):
    import export_demo_site as site

    monkeypatch.setattr(site, "OUT", tmp_path)
    site.export(tmp_path)
    monkeypatch.setattr(site.stale, "__defaults__", (tmp_path,))
    assert site.main(["--check"]) == 0
    with (tmp_path / "app.js").open("a") as file:
        file.write("// one more line\n")
    assert site.main(["--check"]) == 1 and "app.js" in capsys.readouterr().err


# --- the whole gate --------------------------------------------------------------------------------------------------


def gate(tmp_path, broken="", python="python-stand-in"):
    """verify.sh in a folder where every check is a stand-in that passes, except the one named."""
    root = tmp_path / "gate"
    (root / "scripts" / "checks").mkdir(parents=True)
    (root / ".git").mkdir()
    shutil.copy(ROOT / "verify.sh", root / "verify.sh")
    tools = tmp_path / "bin"
    tools.mkdir()
    stand_in = (
        f'#!/bin/sh\ncase "$*" in *{broken or "nothing-is-broken"}*) echo "this one is broken"; exit 1;; esac\nexit 0\n'
    )
    bare = '#!/bin/sh\ncase "$*" in *"import pytest"*) exit 1;; *--version) exit 0;; esac\necho "no such package"; exit 1\n'
    for name, text in {"python-stand-in": stand_in, "git": stand_in, "npm": stand_in, "bare-python": bare}.items():
        (tools / name).write_text(text)
        (tools / name).chmod(0o755)
    env = {"PATH": f"{tools}:/usr/bin:/bin", "PYTHON": str(tools / python), "TMPDIR": str(tmp_path / "tmp")}
    (tmp_path / "tmp").mkdir()
    (root / "node_modules").mkdir()
    done = subprocess.run(["bash", str(root / "verify.sh")], env=env, capture_output=True, text=True, timeout=60)
    assert list((tmp_path / "tmp").iterdir()) == []  # its own folder is gone, whatever happened
    return done.returncode, done.stdout


@pytest.mark.skipif(sys.platform == "win32", reason="verify.sh is a shell script")
def test_the_gate_passes_only_when_every_check_does(tmp_path):
    code, said = gate(tmp_path)
    assert code == 0 and "ALL CHECKS PASSED (15)" in said


@pytest.mark.skipif(sys.platform == "win32", reason="verify.sh is a shell script")
@pytest.mark.parametrize(
    "broken",
    ["ruff check", "ruff format", "pyright --pythonpath", "diff --check", "check_scripts", "silent check", "pytest -q",
     "check_samples", "check_serves", "check_numbers", "export_demo_site", "check_name", "check_keys"],
)  # fmt: skip
def test_the_gate_blocks_on_each_check_and_shows_why(tmp_path, broken):
    code, said = gate(tmp_path, broken.replace(" ", "\\ "))
    assert code == 1 and "ALL CHECKS PASSED" not in said
    assert "FAIL" in said and "this one is broken" in said and "FAILED" in said


@pytest.mark.skipif(sys.platform == "win32", reason="verify.sh is a shell script")
def test_the_gate_stops_when_its_tools_cannot_be_installed(tmp_path):
    code, said = gate(tmp_path, python="bare-python")
    assert code == 1 and "FAIL  the pinned tools could not be installed" in said and "no such package" in said
    assert "ok    " not in said  # nothing was checked


# --- the commit hook -------------------------------------------------------------------------------------------------


def message(repo, text):
    file = repo.parent / "message"
    file.write_text(text)
    done = subprocess.run(
        [sys.executable, str(CHECKS / "commit_msg.py"), "--root", str(repo), str(file)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    return done.returncode, done.stdout


@pytest.mark.parametrize(
    "text,words",
    [
        ("Update things\n", "start with `type"),
        ("feat: " + "x" * 64 + "\n", "70 characters"),
        ("feat: one\ntwo\n", "second line empty"),
        ("fix: one\n\nBug-Case: a\n", "`QA-Pending: ...`"),
        ("fix: one\n\nBug-Case:\nQA-Pending: none\nIndependent-Review: none\n", "`Bug-Case: ...`"),
        ("\n# only a comment\n", "start with `type"),
    ],
)
def test_a_message_in_another_form_is_refused(repo, text, words):
    code, said = message(repo, text)
    assert code == 1 and words in said


@pytest.mark.parametrize("text", ["feat(page): one more friend\n\nWhy.\n", "docs: x\n", "Merge branch 'a'\n"])
def test_a_message_in_the_agreed_form_passes(repo, text):
    assert message(repo, text) == (0, "")


def verified(repo):
    seen = str(repo.parent / "seen.json")
    for what in ("seen", "keep"):
        done = subprocess.run(
            [sys.executable, str(CHECKS / "verified.py"), what, seen, "--root", str(repo)],
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert done.returncode == 0, done.stderr


def test_a_fix_is_committed_only_as_it_was_verified(repo):
    (repo / ".gitignore").write_text(".local/\n")
    (repo / "a.py").write_text("one\n")
    (repo / "gone.py").write_text("old\n")
    git(repo, "add", "-A")
    assert "run ./verify.sh first" in message(repo, FIX)[1]
    verified(repo)
    assert message(repo, FIX) == (0, "")
    assert git(repo, "commit", "-qm", "feat: start").returncode == 0
    (repo / "a.py").write_text("two\n")
    (repo / "gone.py").unlink()
    git(repo, "add", "-A")
    code, said = message(repo, FIX)
    assert code == 1 and "a.py is not as it was" in said and "gone.py is not as it was" in said
    verified(repo)
    assert message(repo, FIX) == (0, "")
    (repo / "a.py").write_text("three\n")  # changed after it was staged: what is committed is still what was verified
    assert message(repo, FIX) == (0, "")


@pytest.mark.skipif(sys.platform == "win32", reason="the hook is a shell script")
def test_the_hook_itself_stops_a_commit(repo):
    shutil.copytree(CHECKS, repo / "scripts" / "checks", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(ROOT / ".githooks", repo / ".githooks")
    git(repo, "config", "core.hooksPath", ".githooks")
    git(repo, "add", "-A")
    refused = git(repo, "commit", "-m", "some words")
    assert refused.returncode != 0 and "commit message:" in refused.stdout + refused.stderr
    assert git(repo, "commit", "-m", "feat: some words").returncode == 0


def test_files_that_change_while_the_checks_run_are_not_called_verified(repo):
    (repo / "a.py").write_text("one\n")
    seen = str(repo.parent / "seen.json")
    command = [sys.executable, str(CHECKS / "verified.py")]
    subprocess.run([*command, "seen", seen, "--root", str(repo)], check=True, timeout=60)
    (repo / "a.py").write_text("two\n")
    done = subprocess.run([*command, "keep", seen, "--root", str(repo)], capture_output=True, text=True, timeout=60)
    assert done.returncode == 1 and "files changed" in done.stdout and not (repo / ".local").exists()
