"""The recorded demo site (docs/demo): built from the page code as it is, complete, and free of anything private."""

import importlib.util
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "docs" / "demo"
UI = ROOT / "src" / "ducklet" / "ui"


def _export_module():
    spec = importlib.util.spec_from_file_location("export_demo_site", ROOT / "scripts" / "export_demo_site.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_export_marks_the_page_as_the_demo_and_sets_the_policy_in_the_page(tmp_path):
    (tmp_path / "data.json").write_text("{}")
    _export_module().export(tmp_path)
    page = (tmp_path / "index.html").read_text()
    assert '<html lang="en" data-demo="1">' in page
    assert 'http-equiv="Content-Security-Policy"' in page and "default-src 'none'" in page
    assert "__TOKEN__" not in page
    assert (tmp_path / "demo.js").exists() and (tmp_path / "assets").is_dir()
    assert (tmp_path / "data.json").read_text() == "{}"  # the recordings are left alone


def test_the_site_runs_the_page_code_as_it_is_now():
    for src in UI.iterdir():
        if src.is_file() and src.suffix in (".js", ".css"):
            assert (SITE / src.name).read_bytes() == src.read_bytes(), f"docs/demo/{src.name} is stale: run scripts/export_demo_site.py"


def test_the_results_screen_shows_the_published_leak_test_without_the_held_drafts():
    site = json.loads((SITE / "results.json").read_text())
    report = json.loads((ROOT / "results" / "leak-report.json").read_text())
    assert site["cases"] == report["cases"] == len(site["rows"]), "docs/demo/results.json is stale: run scripts/export_demo_site.py"
    assert [row["lesson"] for row in site["rows"]] == [row["lesson"] for row in report["rows"]]
    assert all("held" not in row.get("ducklet", {}) for row in site["rows"])


def test_every_friend_has_the_one_problem_recorded_with_their_voice():
    index = json.loads((SITE / "data.json").read_text())
    assert set(index["recordings"]) == {"leo", "rin", "kai", "roxy", "mia"}
    assert index["title"] == "Digit sum"
    for friend, file in index["recordings"].items():
        rec = json.loads((SITE / file).read_text())
        assert rec["friend"] == friend and rec["problem"] == index["problem"]
        posts = [i["path"] for i in rec["items"] if i.get("x") and i["method"] == "POST"]
        for step in ("/understand", "/plan", "/run", "/trace", "/predict", "/explain", "/finish"):
            assert any(p.endswith(step) for p in posts), f"{friend}: no {step}"
        assert rec["audio"].get(friend), f"{friend}: no voice"
        for lines in rec["audio"].values():
            for path in lines.values():
                assert (SITE / path).exists(), path


def test_the_recordings_hold_no_key_token_or_path_of_this_machine():
    secret = re.compile(r"AIza[0-9A-Za-z_-]{20}|sk_[0-9a-f]{20}|xi-api-key|/Users/|/home/|/private/|//127\.0\.0\.1|//localhost")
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
