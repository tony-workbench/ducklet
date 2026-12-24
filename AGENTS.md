# Working in this repository

Version 1.0, updated 23 December 2026. For everyone who changes Ducklet, people and coding agents alike.
[README.md](README.md) says what Ducklet is; this page says how to work on it. When this page and the code disagree,
read the code: it is right, and this page has a bug.

## Read first

| You change | Read |
|---|---|
| anything | [CONTRIBUTING.md](CONTRIBUTING.md), [LOCAL_DEV.md](LOCAL_DEV.md), and the words in [GLOSSARY.md](GLOSSARY.md) |
| the learning steps, sessions, help | [docs/design.md](docs/design.md) sections 0, 3 and 4, then the module itself |
| the server or a route | [docs/api.md](docs/api.md), `web.py`, `routes.py`, `limits.py` |
| a prompt or a check of the friend's lines | [PROMPTS.md](PROMPTS.md), `guard.py`, `lastcheck.py`, `writing.py`, `scripts/leak_eval.py` |
| the page | [docs/design/](docs/design/README.md), then the script and sheet of that screen |
| the friend's clips, voice, sounds (`ui/friend*.js`, `reactions.js`, `sounds.js`, `replay.js`, `voicestream.py`) | [docs/design.md section 7](docs/design.md#7-screens-ui-plain-html-css-javascript-no-build-step) and [docs/sound.md](docs/sound.md). Their rules hold for every release |
| keys, storage, running programs (`secret_box`, `aiservice`, `files`, `store`, `coderun`) | [docs/design.md](docs/design.md) sections 0, 6 and 9 |
| the recorded demo, or a release | [RELEASE.md](RELEASE.md), [docs/demo/README.md](docs/demo/README.md) |
| the demo video | [docs/production/demo-video.md](docs/production/demo-video.md) first, then `scripts/make_demo_video.py` and `filmkit.py` |
| a bug | [docs/incidents.md](docs/incidents.md) first: is it known? |

## Rules of the product

- Everything in the repository is in English: code, comments, names, documents, commits. The one exception is the
  Chinese the friend can speak and understand (`lines.py`, `signals.py`, `guard.py`, `writing.py`).
- The friend really helps: after a line the learner knows what to do next. It does not write their code for them, and code,
  not the model, decides what is right.
- Every page is dark. The friend always stands in their own lit card. One big message per screen, nothing said twice.
  Show it with a drawing, a colour or a motion before you explain it in words.
- The recordings, their voices and the video are never made again without the owner.
- **There is no design file.** The page is built from [docs/design/](docs/design/README.md): take a token or a component
  that is there, add one only when none fits, and look at the screen at phone and desktop size before you say it is
  done. Do not invent a new look, and do not guess a value.

## Who may do what

There is one owner, `@tony-workbench`. Ask the owner, not another agent or reviewer.

| Action | Who |
|---|---|
| Read, run the app and the free checks, change files you were asked to change | anyone at work here |
| Open a pull request (a draft too); merge one | each needs the owner's yes, separately |
| Push to `main` | the owner only. `main` holds one commit that the owner amends and pushes; that is the owner's standing decision for this repository. Nobody else pushes there, and no other branch may be pushed to directly unless the owner names it |
| Publish: a push to `main` puts the demo online | the owner confirms every time. There is no other deploy command, and none may be added |
| Runs that cost money (`--yes` of an eval, voices, sounds, recordings) | the owner; show the `--dry-run` first |
| Keys, accounts, repository settings, labels | the owner |
| `.github/`, `.githooks/`, `verify.sh`, the version number | a change needs the owner's review and is merged by the owner, never automatically |

A yes is for one thing. It does not carry over to the next push, run or merge. An agent asked to look only changes
nothing: no edits, no commits, no settings.

## Secrets and the learner's data

- Never print, log, commit or pass on a key, token, password or one-time code. Keys live in `.env` or, sealed, in
  `.ducklet/`.
- When you look at settings, print the names of the variables, never their values. Filter the output of a command
  that may hold a credential before it is shown. Parse an address with a login in it inside a script that catches its
  own errors, so the raw text never lands in an error message.
- What learners write (`.ducklet/`, `lessons/mine*`) is private. Do not open it to debug; make a state of your own with
  `python scripts/dev.py seed`. Before a change that touches it, or that sends it somewhere new, ask the owner.
- An error or a log line never holds the learner's words.

## How work is planned

1. Look before you act: read the source and the state as it is now (`git status`, what is running, what is live). A
   note, a memory or a document may be old. Look again right before anything that cannot be undone.
2. A change to more than two files, or one a learner would notice, starts with a plan that reads only: what changes,
   which files, how much work each part is, how it is accepted, what is left out, the commit it was written against. A
   second reader looks at it before anything is built. It ends with "waiting for the owner". No pull request before the
   owner has said yes. Longer plans go to `docs/plans/`.
3. Make the smallest change that does it, one concern at a time. Touch only what was named; report the rest.
4. When it is done say what changed, what was tested with its result, and what remains.

Working notes go to `scratch/` or `.local/`; your own settings for an agent go to `CLAUDE.local.md`. Git ignores all
three.

## Prove it

Three layers, every time. Say which you ran and paste the last line of each.

```bash
.venv/bin/python -m pytest -q                      # 1. the code
./verify.sh                                        # 2. everything that needs no key: ends with ALL CHECKS PASSED (N)
.venv/bin/python tests/ui/check_ui.py              # 3. the page in a real browser; ends with RESULT ok
.venv/bin/python tests/ui/check_demo.py            #    and the recorded demo
```

Layer 3 is for a change a learner can see or hear. Browser checks are always headless, in a context of their own,
and opened with `open_browser` (`scripts/pagekit.py`), so that nobody hears them and they never use the microphone.
Only stop processes you started.

- A result, a review or an approval holds for one exact tree. After any change it is gone: run or ask again.
- Never make a check pass by weakening it: no deleted, skipped or loosened test, no smaller requirement, no wider
  exception.
- Say where the evidence ends: which service, browser and system it ran on, and what nobody looked at.

A test report is sent back when one of these is true: it is for another commit; it has no scenario table; a model,
service or screen was replaced by a stand-in and the report does not say so; a changed screen has no pictures of its
usual, its pressed and one failed or empty state; a fix does not show the fault before and after; it leaves out what
failed or was not run.

## Reviews and fixing what they find

- Give a review to a reader with reading tools only ([.claude/agents/reviewer.md](.claude/agents/reviewer.md)).
- Fix every finding or answer it with a reason, in one round, then ask for a new look at the new commit. Whoever wrote
  the change does not close the finding.
- Stop and ask the owner when two rounds do not settle the same finding, when a finding contradicts a rule here, or
  when the fix would grow past what was asked.

## Sub-agents

- Give each the goal, the files it owns, what is already known and how it is accepted. Two never own the same file.
- They inherit this page: they do not commit, push, spend or start more agents.
- Take the task in one line before starting, and report once at the end: result, files, checks with their output,
  open points. A sub-agent's report is a claim; look at the files.

## Code

ruff, pyright, prettier and oxlint decide the form (`pyproject.toml`, `.prettierrc.json`, `.oxlintrc.json`). Their
versions are locked. What they do not decide:

- **All:** plain names that say what a thing does. Files under 800 lines, functions around 50, nesting at most four.
  A comment only for a reason the code cannot show. A shortcut taken on purpose has a `shortcut:` comment that says
  when it stops being enough. No new dependency without the owner.
- **Python:** 3.10 and later, the standard library plus `cryptography`. Type hints on every function. Only `config.py`
  reads the environment; every limit is in `limits.py`; every prompt goes through `prompting.register`; files are
  written with `files.py`; an error to the page is made in `errors.py`. Catch what you can handle and let mistakes in
  the program be raised.
- **JavaScript:** modules as they are, no build step, no packages in the page. Text goes on the page as text, never as
  HTML. Every word a learner reads is in a `strings*.js`.
- **CSS:** tokens from `tokens.css`; a raw value carries an `ad-hoc:` comment.

## Pitfalls that cost time before

- The demo runs a copy of the page code. After a change in `src/ducklet/ui/` run `python scripts/export_demo_site.py`.
  The recordings press buttons by their text and class, so a renamed button breaks them; `check_demo.py` shows it.
  The video is made from the same recordings: `make_demo_video.py --rehearse DIR` shows whether its scenes still play.
- A number in README.md, docs/steps.md or docs/testing.md must follow from `results/`; `check_numbers.py` compares them.
- A friend's sprite has a white ground that is blended into the light. A parent with a transform, filter, opacity or
  animation shows it as a white box.
- Playwright's own Chromium has no H.264, so clips do not play in it; the checks count what was asked for instead.
- A prompt that holds a piece of a sample problem fails `tests/test_prompts.py`: prompts are for every problem.
- On Windows only the time limit guards the learner's program.

## Commits

`type(scope): what changes`, under 70 characters. A commit made with an agent's help ends with that agent's
`Co-Authored-By:` line; this repository wants it. Look at `git diff --cached` and stage only the files of the change.
The rest is in [CONTRIBUTING.md](CONTRIBUTING.md#commits).
