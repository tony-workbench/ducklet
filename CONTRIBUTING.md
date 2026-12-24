# Contributing

Issues are welcome. The [licence](LICENSE) does not allow changed copies, so pull requests from outside are not taken.

Version 1.1, updated 22 December 2026. Owner and maintainer: `@tony-workbench`. The rest is the owner's own working
guide, for the owner and the agents that work with them. It is the one place that says how a change gets into Ducklet; it
stays at this address and its changes are listed [at the end](#changes-to-this-page). The rules for the product and for
agents are in [AGENTS.md](AGENTS.md).

## Your first hour

1. Play the [recorded demo](https://tony-workbench.github.io/ducklet/) once; it takes about five minutes.
2. `python scripts/dev.py up`, then `python scripts/dev.py serve --rules`: the app without a key, on a state of its own
   ([LOCAL_DEV.md](LOCAL_DEV.md)).
3. Read [docs/steps.md](docs/steps.md) and [the parts](docs/design.md#0a-the-parts).
4. Follow one press through the code: "Run the tests" goes `ui/code-write.js`, `ui/api.js`, `routes.py`, `codeapp.py`,
   `coding.py`, `codetests.py`, `coderun.py`, and back.
5. Run `./verify.sh`.

A change often has more than one place: a prompt also touches [PROMPTS.md](PROMPTS.md) and its measurement, a limit both
`limits.py` and `ui/limits.js`, the page also the copy in `docs/demo/` and the pictures in `tests/ui/baseline/`.

## From idea to main

1. **Plan.** A change to more than two files, or one a learner would notice, starts with a short plan the owner says yes
   to ([AGENTS.md](AGENTS.md#how-work-is-planned)). No pull request before that.
2. **Change** on a branch from `main`, one concern per pull request.
3. **Check:** `./verify.sh`, and the browser checks for a changed screen.
4. **Pull request.** It picks one class and fills the [template](.github/pull_request_template.md):
   - **Class A**: something new, anything a learner notices, stored data or a release. Sections 1 to 4.
   - **Class B**: a fix, a change inside the code, checks, documents. Sections 1, 3 and 4.
5. **Review**, fixes, a new look at the newest commit. Then the owner merges.

An agent's change reaches `main` only through a pull request with green checks and the owner's approval. The owner keeps
`main` as one commit and pushes it directly.

### Sent back before anyone reads the code

- It is not finished. Close it and go on working on the branch.
- A section of the template is missing. "None" is an answer, an empty line is not.
- It has more than 250 commits: squash or split it.
- A changed screen has no pictures or recording in the pull request itself, or its design check is not done.
- A class A change has not been tried in the running app.

### Who reads it

Two readers, one of them the owner. [CODEOWNERS](.github/CODEOWNERS) asks for the owner on every path and again on the
security paths.

- The owner is the only one who approves, sets a label or merges, and has the last word when readers disagree. A
  finding that is dropped or made smaller gets a written reason.
- The second reader, a person or a [reading agent](.claude/agents/reviewer.md), leaves one comment with findings and a
  verdict for a named commit. It does not approve or merge.
- **A security read is a must** when a change touches `web.py`, `routes.py`, `config.py`, `secret_box.py`,
  `aiservice.py`, `voice_settings.py`, `coderun.py`, `tracer.py`, `.github/`, `.githooks/`, `verify.sh`, `pyproject.toml` or
  a lock file. If nobody was asked for it, the first reader asks.
- A change to the page also gets a design check against [docs/design/qa.md](docs/design/qa.md). What blocks there is
  closed before the merge. No change to the page, no design check.
- `.github/`, `.githooks/` and `verify.sh`: the checks and `actionlint` are green, the owner sets `ci:reviewed` after the last
  push, and the owner merges. Never automatically.

### Labels

`review:blocked`, `review:pending` and `review:ready` follow the newest commit by themselves (`review-board.yml`), with one
comment that says where things stand. `ci:reviewed` is the owner's.

## Commits

`type(scope): what changes`, under 70 characters, then an empty line and the details. Types: feat, fix, docs, style,
refactor, perf, test, build, ci, chore, revert. `python scripts/dev.py up` turns on the hook that checks this. A squashed
commit keeps the form and its body sums up everything in it. Look at `git diff --cached` and stage only what belongs to
the change; never `.venv`, `.local/` or a key.

A fix is written `fix(<part>): ...` and ends with:

```text
Bug-Case: <the case, or the name of its test>
QA-Pending: <what is still to be looked at by hand, and where; or none>
Independent-Review: <who or what else read exactly this; "pending" after reading it only yourself; or none and why>
```

At least one `Bug-Case`, exactly one of each of the others. The hook also wants the files to be the ones the last passing
`./verify.sh` saw.

## Bugs

1. **Look first.** Search [docs/incidents.md](docs/incidents.md) and the open issues by symptom, screen and system, and
   `ls .local/bugfix/`. If the case is there, go on with it and check whether its status still holds.
2. **Pick the way.**
   - *Light:* the cause is plain, one part owns it, at most three low-risk files change and one check proves it. Note it
     (recorded), fix it with a test that failed before, run the check (verified).
   - *Full:* everything else, and always when it is about how something looks, moves or sounds, about two tabs or two
     requests at once, about security or a release, when you are not sure, or when a fix failed before. A light case
     that grows or fails its check becomes a full one.
3. **Always the full way**, whatever the size: `web.py`, `routes.py`, `config.py`, `secret_box.py`, `aiservice.py`,
   `voice_settings.py`, `coderun.py`, `tracer.py`, `guard.py`, `lastcheck.py`, `writing.py`, `session.py`, `files.py`,
   `store.py`, `limits.py`, `ui/app.js`, `ui/api.js`, `.github/`, `.githooks/`, `verify.sh`, and scripts that record or publish.
4. **Keep the case** in `.local/bugfix/<case>/`, which git ignores: `case.md` with symptom, steps, cause and state, and the
   logs. A full case goes from diagnosing to implementing, verifying, verified and reviewed. A fault a learner could have
   met also gets an entry in [docs/incidents.md](docs/incidents.md) before the fix.
5. **Show both:** the fault before, and the same steps after.

| Severity | Means |
|---|---|
| blocker | a problem cannot be worked through, the learner's work is lost or damaged, a key gets out, or the friend writes the solution |
| high | a main part is broken and the way around it is awkward |
| medium | something local fails and the steps still work |
| low | wording, look, a rare case |

### Issues

An issue moves through these states; its label names the state it is in
(`.github/labels.json`), and a comment says why:

`new` (nobody looked yet) → `needs answer` (a question to the reporter; closed after 30 days of silence) or `confirmed`
(it happens here, with severity and size) → `ready` or `closed` with the reason. Ready means that someone, or an agent,
can start from the issue alone: what is wrong, how to see it, which files, how it is accepted.

## When a check fails

| It says | Why | Do this |
|---|---|---|
| `FAIL format (ruff)` | a file is not formatted | `python -m ruff format .` |
| `FAIL page code` with prettier | the same for the page | `npm run format` |
| `FAIL every published number follows from its rows` | a document and `results/` differ | the message names the file and the words it looked for |
| `FAIL live demo: the page code is current` | the page changed and its copy did not | `python scripts/export_demo_site.py` |
| `FAIL live demo: every friend recorded and voiced` | a recorded step or line does not fit the page any more | put the old button text or class back; new recordings are the owner's decision |
| `FAIL no keys in the files` | a key, a home folder or an address of a person is in a file | take it out. If it was ever pushed, the owner makes a new key |
| `the pinned tools could not be installed` | no network or no Python 3.10 | `python scripts/dev.py doctor` |
| `files changed while the checks ran` | something was saved meanwhile | run `./verify.sh` again |
| `pip` says a hash does not match | `pyproject.toml` changed and the lock files did not | the commands under [Dependencies](LOCAL_DEV.md#dependencies) |
| CI: `Workflows (actionlint)` | a mistake in a workflow file | it prints the line |
| CI: `guard` is red | the change touches what runs in CI | the owner reads it and sets `ci:reviewed` |
| `look` names a changed screen | it differs from its picture | [docs/design/qa.md](docs/design/qa.md#when-a-picture-differs) |
| `Executable doesn't exist` | the browser for Playwright is missing | `python -m playwright install chromium webkit` |

## Changes to this page

A change raises the version, adds a line here, and is named in the pull request or the commit with what is new, who
decided it and from when. AGENTS.md and the template change in the same commit when they carry the same rule.

- **1.1** (22 December 2026, the owner): pull requests from outside are not taken, as the licence says; issues are.
- **1.0** (21 December 2026, the owner): first version.
