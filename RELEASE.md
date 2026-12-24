# Releases

Version 1.0, updated 23 December 2026. Pushing `main` is the release: GitHub Pages serves `docs/` from it, and the app is
installed from the same tree. There is no server and no package upload, and no other way to publish may be added.

## 0.1.0, page `768572e0c59f147c`

**What changed:** the first answer about a mistake points at the line and leaves the repair for the next one, the check of a
friend's calculations, the demo, its recordings and the video; all of 0.1.0 is in [CHANGELOG.md](CHANGELOG.md#010).
**Built on** commit `b6f55d1`, which was live before it.

**Goes back to:** page and app of `b6f55d1`. Because `main` is one commit that is amended, keep that commit locally
(`git tag live-before b6f55d1`, not pushed) until the new one is confirmed.

**Checked** on 23 December 2026, on macOS: `./verify.sh` ends with `ALL CHECKS PASSED (15)`, `tests/ui/check_ui.py` with
`RESULT ok: 24 checks`, and `tests/ui/check_demo.py` with `RESULT ok`.

**What each part does:** the demo page changes; there is no backend. The five recordings are new, made with
`claude-sonnet-5-6` and the same five voices, and so are the first screen and the video. In the app, a friend's
words are kept above the answer box on small phones, and code works out the calculations it can read in a line before it is said.

**Upgrading a local copy:** keys saved by an earlier version are pasted once more on the Settings page. Everything
else in `.ducklet/` is read as it is, and `partners.json` is taken over by itself. The old folder name `.studyfriend/` is not
read any more: rename it to `.ducklet/`.

## Before the push

1. [ ] The version is right in `pyproject.toml` and `src/ducklet/__init__.py`, and CHANGELOG.md has its entry.
2. [ ] The demo page is current: `python scripts/export_demo_site.py`. If the recordings changed, the video is rendered again:
   `python scripts/make_demo_video.py`, and checked as in [docs/production/demo-video.md](docs/production/demo-video.md).
3. [ ] Numbers in the documents come from the reports in `results/`: `python scripts/checks/check_numbers.py`.
4. [ ] `./verify.sh` ends with `ALL CHECKS PASSED (N)`, here and in a clean checkout with a new environment that holds only
   what the README installs (`pip install -e .`): a package that happens to be on this computer hides a missing one.
5. [ ] `python tests/ui/check_ui.py` and `python tests/ui/check_demo.py` end with `RESULT ok`.
6. [ ] The requirements that changed are looked at in the running app ([docs/product.md](docs/product.md#acceptance)).
7. [ ] What data goes where still matches [docs/use.md](docs/use.md#your-data), and the terms linked there were opened again.
8. [ ] The keys check in step 4 covers the tree; the staged files are looked at with `git diff --cached --stat`.
9. [ ] `python scripts/live_demo.py keep`: the live site is as committed, and a copy of it is kept.
10. [ ] The table below has the new row, with the page code from `docs/demo/version.json`.
11. [ ] **The owner says yes to this push.**

Nobody but the owner pushes.

## After the push

```bash
python scripts/live_demo.py check --browser
```

It reads the public pages, compares them with `docs/demo/` and plays the demo to its end. Pages can take a few minutes to
follow. Then look at the page once on a phone, and fill in "Live" below.

## The way back

If the check fails or the live page is broken, go back first and look for the reason afterwards:

```bash
python scripts/live_demo.py back        # puts the last kept copy into docs/demo/
```

The owner commits and pushes it and runs the check again. This undoes the public demo only. To undo the app as well, the
owner puts `main` back to the commit in the "Goes back to" column. A learner's `.ducklet/` stays where it is; an older
version refuses files of a newer format and leaves them alone.

## Record

The receipt with the exact time, version, page code and commit is written by `live_demo.py` to
`.local/releases/`. This table is the public side of it. The page code is `code` in `docs/demo/version.json`; `git log -p --
docs/demo/version.json` finds its commit.

| Date (UTC) | Version | Page code | Goes back to | Backend change | Live |
|---|---|---|---|---|---|
| 2026-12-16 | 0.1.0 | before page codes | none | none | commit `b4ee41c` |
| 2026-12-22 | 0.1.0 | `3cd88331d5ab2a29` | `b4ee41c` | none | commit `29115fe` |
| 2026-12-23 | 0.1.0 | `639288b3f47a549d` | `29115fe` | none | commit `30463ef` |
| 2026-12-23 | 0.1.0 | `b995b5cc6ade8d1a` | `30463ef` | none | commit `b6f55d1` |
| at the owner's push | 0.1.0 | `768572e0c59f147c` | `b6f55d1` | none | filled in after `live_demo.py check` |

## Measured results

| What | Where the result is | How it is made |
|---|---|---|
| Does the friend help, and leave the writing to the learner? | `results/claude/leak-report.json`; `friends-report.json` for all five friends | `scripts/leak_eval.py` |
| Does the first answer point at the line, and the second tell the repair? | `results/claude/first-look-report.json`; `first-look-report-1.json` for the set before | `scripts/first_look_eval.py` |
| Are the friends' calculations right? | `results/claude/sums-report.json` | `scripts/sums_eval.py` |
| Do the five friends sound different? | `results/claude/persona-report.json` | `scripts/persona_eval.py` |
| How good is the grader? | `results/claude/judge-report.json`; its lines are in `results/calibration/` | `scripts/judge_check.py` |
| How long does an answer take? (target 3.5 s, mean and P95) | not met: 5.3 s and 7.0 s for a first answer with a key ([how](docs/testing.md#speed)) | `scripts/first_look_eval.py` |

Runs with Gemini on the prompts before these are in `results/`. The numbers and what they leave out are in [docs/testing.md](docs/testing.md).
