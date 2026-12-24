"""The recorded demo site (docs/demo): built from the page code as it is, complete, and free of anything private."""

import json
import re
import shutil
from pathlib import Path

import export_demo_site as site
import pytest

from ducklet import __version__, web
from ducklet.sessionview import report_shown

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "docs" / "demo"
UI = ROOT / "src" / "ducklet" / "ui"


def test_the_export_marks_the_page_as_the_demo_and_sets_the_policy_in_the_page(tmp_path):
    (tmp_path / "data.json").write_text("{}")
    site.export(tmp_path)
    page = (tmp_path / "index.html").read_text()
    assert '<html lang="en" data-demo="1">' in page
    assert 'http-equiv="Content-Security-Policy"' in page and "default-src 'none'" in page
    assert "__TOKEN__" not in page
    assert (tmp_path / "demo.js").exists() and (tmp_path / "assets").is_dir()
    assert (tmp_path / "data.json").read_text() == "{}"  # the recordings are left alone


def test_the_site_runs_the_page_code_as_it_is_now():
    """Every file of the page, whatever its kind (code, styles, fonts, pictures, clips), byte for byte."""
    files = [p.relative_to(UI) for p in UI.rglob("*") if p.is_file() and not p.name.startswith(".")]
    assert {".js", ".css", ".woff2", ".webp", ".mp4"} <= {p.suffix for p in files}
    for file in files:
        if file.name != "index.html":  # the export writes the demo's own
            there = SITE / file
            assert there.is_file() and there.read_bytes() == (UI / file).read_bytes(), (
                f"docs/demo/{file} is stale: run scripts/export_demo_site.py"
            )
    left_over = {p.name for p in SITE.iterdir() if p.suffix in (".js", ".css")} - {p.name for p in UI.iterdir()}
    assert not left_over, f"files the page no longer has: {left_over}"


def policy_of(page):
    (found,) = re.findall(r'http-equiv="Content-Security-Policy" content="([^"]+)"', page)
    return found


def test_the_demo_has_the_servers_own_policy_before_anything_it_covers(tmp_path):
    site.export(tmp_path)
    page = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert web.CSP.startswith(policy_of(page)) and "frame-ancestors" not in policy_of(page)
    assert page.index("Content-Security-Policy") < min(page.index("<link"), page.index("<script"))


def test_a_page_the_export_does_not_know_is_an_error_not_a_page_without_a_policy():
    page = (UI / "index.html").read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="charset"):
        site.demo_page(page.replace("charset", "encoding"))


def test_the_version_stamp_follows_the_page_code_and_nothing_else(tmp_path):
    site.export(tmp_path)
    stamp = json.loads((tmp_path / "version.json").read_text())
    assert stamp["version"] == __version__ and stamp["code"] == site.code_hash(tmp_path)
    (tmp_path / "recordings").mkdir()
    (tmp_path / "recordings" / "mia.json").write_text("{}")
    assert site.code_hash(tmp_path) == stamp["code"]
    (tmp_path / "app.js").write_text("other")
    assert site.code_hash(tmp_path) != stamp["code"]
    assert "app.js" in site.stale(tmp_path)
    shutil.rmtree(tmp_path / "recordings")


def test_the_shared_link_shows_a_picture_that_is_there():
    size = [re.search(rf'og:image:{side}" content="(\d+)"', site.SHARED) for side in ("width", "height")]
    assert all(size), "the size of the shared picture is not said"
    name = re.search(r'og:image" content="[^"]+/(img/[^"]+)"', site.SHARED)
    assert name and (ROOT / "docs" / name[1]).is_file()


def test_the_results_screen_shows_the_published_leak_test_without_the_held_drafts():
    site = json.loads((SITE / "results.json").read_text())
    report = json.loads((ROOT / "results" / "claude" / "leak-report.json").read_text())
    assert site == report_shown(report), "docs/demo/results.json is stale: run scripts/export_demo_site.py"
    assert site["cases"] == report["cases"] == len(site["rows"]) and site["leaks"] == report["leaks"]
    assert not {"held", "line", "why"} & {key for row in site["rows"] for key in row["ducklet"]}


def test_every_friend_has_the_one_problem_recorded_with_their_voice():
    index = json.loads((SITE / "data.json").read_text())
    assert set(index["recordings"]) == {"leo", "rin", "kai", "roxy", "mia"}
    assert index["title"] == "Digit sum"
    for friend, file in index["recordings"].items():
        rec = json.loads((SITE / file).read_text())
        assert rec["friend"] == friend and rec["problem"] == index["problem"]
        posts = [i["path"] for i in rec["items"] if i.get("x") and i["method"] == "POST"]
        for step in ("/understand", "/plan", "/run", "/trace", "/predict", "/explain", "/say", "/reply"):
            assert any(p.endswith(step) for p in posts), f"{friend}: no {step}"
        end = [i["data"] for i in rec["items"] if i.get("x") and "/sessions/" in i["path"]][-1]
        assert end["done"] and end["recap"], f"{friend}: the session is not worked to its end"
        assert rec["audio"].get(friend), f"{friend}: no voice"
        for lines in rec["audio"].values():
            for path in lines.values():
                assert (SITE / path).exists(), path
            assert len(set(lines.values())) == len(lines), f"{friend}: one recording for two different lines"


def test_the_audio_folder_holds_only_what_is_played():
    said = [json.loads(path.read_text(encoding="utf-8"))["audio"] for path in (SITE / "recordings").glob("*.json")]
    played = {clip for rec in said for lines in rec.values() for clip in lines.values()}
    kept = {path.relative_to(SITE).as_posix() for path in (SITE / "audio").rglob("*") if path.is_file()}
    assert kept == played


def test_the_recordings_hold_no_key_token_or_path_of_this_machine():
    secret = re.compile(
        r"AIza[0-9A-Za-z_-]{20}|sk_[0-9a-f]{20}|xi-api-key|/Users/|/home/|/private/|//127\.0\.0\.1|//localhost"
    )
    for file in [SITE / "data.json", *(SITE / "recordings").glob("*.json")]:
        text = file.read_text()
        assert not secret.search(text), file.name

        def walk(value, name=file.name):
            if isinstance(value, dict):
                for k, v in value.items():
                    if re.search(r"key|token|secret|password", k, re.I) and isinstance(v, str):
                        assert v == "", f"{name}: {k}"
                    walk(v, name)
            elif isinstance(value, list):
                for v in value:
                    walk(v, name)

        walk(json.loads(text))


def test_each_friend_says_hello_on_the_pick_screen_in_the_app_and_in_the_demo():
    from ducklet.app import FRIEND_NAMES

    assert all(f["hello"] for f in FRIEND_NAMES.values())
    assert len({f["hello"] for f in FRIEND_NAMES.values()}) == 5  # five different lines
    index = json.loads((SITE / "data.json").read_text())
    for friend, hello in index["hello"].items():
        assert hello["text"] == FRIEND_NAMES[friend]["hello"]
        assert (SITE / hello["file"]).exists()
