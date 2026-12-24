# Working on Ducklet on your computer

Version 1.0, updated 21 December 2026, for Ducklet 0.1.0. For learners there is [docs/use.md](docs/use.md); this page is for
changing the code. When a port, a path or a version here differs from what the start prints, the start is right.

## Which document says what

| Document | Holds |
|---|---|
| [README.md](README.md) | the front page: what it is and how to start |
| [AGENTS.md](AGENTS.md) | the rules for working here |
| [CONTRIBUTING.md](CONTRIBUTING.md) | how a change gets in, bugs, what to do when a check fails |
| this page | tools, starting, checking and repairing a local copy |
| [RELEASE.md](RELEASE.md), [CHANGELOG.md](CHANGELOG.md) | what is out, and what changed |
| [docs/](docs/design.md) | [design](docs/design.md), [API](docs/api.md), [look](docs/design/README.md), [tests](docs/testing.md), [requirements](docs/product.md), [decisions](docs/decisions.md), [known faults](docs/incidents.md) |

Notes of your own stay in `scratch/` or `.local/`, which git ignores.

## Start

```bash
python scripts/dev.py doctor    # what is here and what is missing; changes nothing
python scripts/dev.py up        # .venv with the locked packages, and the commit hook
python scripts/dev.py setup     # optional: walks you through keys and tools
python scripts/dev.py serve --rules    # the app without a model, on http://127.0.0.1:8766/
```

Open the whole address it prints, with `#key=...`. `serve` makes a sample state first if there is none. `down` stops the app
that `serve` started; `reset` empties the state after a question. Leave `--rules` out to use your key.

By hand: `python -m venv .venv`, then with its Python
`pip install --require-hashes -r requirements/dev.txt && pip install --no-deps -e .`, or `uv sync --locked --extra dev`.

## Where things come from

| What | Read from |
|---|---|
| Port | `--port`; 8765 for `ducklet serve`, 8766 for `scripts/dev.py serve` |
| Keys | the Settings page (`ai.json`, `voice_settings.json`, sealed), else `GEMINI_API_KEY` and `ELEVENLABS_API_KEY` from the environment, else from `.env` |
| Settings | the environment, else `.env`; all of them in [docs/use.md](docs/use.md#other-settings) |
| The learner's work | `DUCKLET_STATE`, `.ducklet/`; development uses `.local/dev/state/` |
| Problems | `DUCKLET_LESSONS`, `lessons/`; development uses its own copy in `.local/dev/lessons/` |
| Fonts | `src/ducklet/ui/assets/fonts/`, served by the app itself |
| Case notes of bugs, eval runs, kept releases | `.local/bugfix/`, `.local/evals/`, `.local/releases/` |
| The version | `src/ducklet/__init__.py`, as `ducklet --version` and `/api/v1/health` give it |

## Is it well?

```bash
curl -s http://127.0.0.1:8766/api/v1/health      # {"ok": true, "version": "0.1.0"}
```

**Without a network:** `serve --rules` asks nothing of any service. All tests run without a key too: they block every
connection that leaves the computer.

**Test on its own:** one file with `.venv/bin/python -m pytest -q tests/test_storage.py`, one check of the page with
`.venv/bin/python tests/ui/check_ui.py --only tour --size phone --out shots`. Both use folders of their own and never touch
`.ducklet/`.

**Everything:** `./verify.sh`. What each check covers: [docs/testing.md](docs/testing.md).

**What happened:** `DUCKLET_TRACE=1` before the start, then `python -m ducklet trace --since 30`. The state is that of
`DUCKLET_STATE`, so for the development app put `DUCKLET_STATE=.local/dev/state` in front.

## Browsers for the page checks

```bash
.venv/bin/python -m playwright install chromium webkit
npm ci --ignore-scripts && npm run check          # Node 22 or newer: format, lint, syntax and unit tests of the page code
```

## Keep a copy of your work

Stop the app, then copy `.ducklet/` and the folders `lessons/mine*` together: Explain keeps copies of your programs in
`lessons/mine-explained/`.

```bash
tar -czf ducklet-backup.tgz .ducklet $(ls -d lessons/mine* 2>/dev/null)
```

The archive holds your keys and the file that opens them (`secret.key`), so keep it as private as the keys. To go back,
stop the app, move the present folders aside and unpack it in the same place.

## When something does not work

| You see | Do this |
|---|---|
| `Port 8765 cannot be used` | another Ducklet may be running: use its address, or start with `--port 8770` |
| "Open the address that Ducklet printed in the terminal" | the address was opened without its `#key=...`, or the app was started again; open the newest one |
| The start stops and names a setting | its value is not one of those the message lists; correct it in `.env` |
| "Check Connection & Save" says the key was refused | paste it again without spaces; check that it belongs to the chosen service and address |
| It asks for a key you had saved | `secret.key` is not the one that sealed it, or an early version saved it: paste it once more |
| The page names a file ending in `.damaged-...` | that file could not be read and was set aside whole. Look at it, repair the JSON, and put it back under its old name while the app is stopped |
| "This was saved by a newer Ducklet" or code `newer_format` | use the newer version, or another `DUCKLET_STATE` |
| No microphone | allow it for `127.0.0.1` in the browser and in the system's privacy settings; talking also needs Gemini or ElevenLabs |
| No voice | the page plays sound only after the first press; ElevenLabs needs one voice per friend (`scripts/design_voices.py`) |
| The demo differs from the app | `python scripts/export_demo_site.py` |
| `Executable doesn't exist` from Playwright | the install line above |
| The checks say Node is not installed | the page code was not checked; install Node 22 |

## Dependencies

Run-time code uses the standard library and `cryptography`. After a change in `pyproject.toml`:

```bash
uv lock
uv export --locked --no-emit-project --no-header --extra test -o requirements/dev.txt
uv export --locked --no-emit-project --no-header --extra dev -o requirements/pages.txt
```
