# Plan: quality round before the next release

Version 1.2, 22 December 2026. Done, except for the push. The response time is measured and over its target.

| | |
|---|---|
| Task | make 0.1.0 dependable: storage, services, page, checks, documents |
| Baseline | branch `main`, commit `b4ee41c` (16 December 2026), which is also what was live |
| Drafted by | Claude, a coding agent, from a reading of the whole tree at that commit |
| Reviews the design | a reading agent. In this round it read the result, not the plan; from now on it reads the plan before building |
| Final yes | `@tony-workbench` |

**Goal.** A learner never loses work, always has a way on when a service fails, and sees the same page as before, only
clearer. Whoever changes Ducklet next can tell from the repository how, and a machine tells them when they broke it.

## Weighed

- **For the learner:** lost cards and a stuck talk hurt trust more than a missing feature. No new feature is in this round.
- **What is there:** the learning logic and its tests are sound. Weak were the edges: files read as empty, each layer
  trying again on its own, a token any program could read, one very long style sheet and script, no documents for contributors.
- **Limits:** one owner; the recordings, voices and video must keep working unchanged; no paid calls while building.
- **Risks:** see below.

| Option | For | Against |
|---|---|---|
| A. Fix only the faults found | small and quick | the next change breaks them again; nothing says how things are meant |
| **B. Fix them at their cause, part by part, with tests and documents** | each part can be looked at alone; the page stays as it is | many files change at once |
| C. Rewrite on a web framework | less own server code | new packages, a build step, and recordings that no longer fit |

**Recommended: B.**

## Agreed before the start

- The recordings, voices and video do not change, so button texts and classes they use stay.
- No new package at run time; no build step.
- Stored work stays readable. Only saved keys must be pasted once more.
- The page changes how it stands on tokens and styles, not what it says or in which order.

## Files

| Part | Files | Work |
|---|---|---|
| Server, storage, services | new `calls`, `errors`, `files`, `housekeeping`, `jobs`, `limits`, `locks`, `log`, `pool`, `routes`, `voiceapp`, `voice_settings`; changed `__init__`, `__main__`, `aiservice`, `app`, `config`, `elevenlabs`, `llm`, `providers`, `review_audio`, `secret_box`, `store`, `trace`, `voice`, `voicestream`, `web`; deleted `partners` | large, about half of it |
| Learning and prompts | new `acting`, `drafts`, `evidence`, `lastcheck`, `lines`, `practice`, `problem`, `prompting`, `sessionview`, `state`, `writing_lines`; changed `actout`, `brain`, `codeapp`, `codelessons`, `coderun`, `codetests`, `coding`, `delivery`, `feedback`, `guard`, `lessons`, `predict`, `prep`, `session`, `signals`, `skills`, `tracer`, `twins`, `writing` | large |
| Page | `ui/` split by screen, `ui/tokens.css`, fonts, `docs/design/`, pictures in `tests/ui/baseline/` | large |
| Checks and scripts | `verify.sh`, `scripts/`, `.github/workflows/`, `.githooks/`, `package.json`, lock files | medium |
| Documents | this folder, the files in the root, `.github/` templates | medium |

The list file by file, for this round: `git diff --name-status b4ee41c` in a clone that still has that commit.

There is no database and there are no usage events, so neither is planned. The API is in [api.md](../api.md).

## When something fails

![One request with failure, timeout and recovery](../figures/one-request.svg)

One budget covers all waits and attempts of a request. A failed service ends in the friend's fixed line or in an error
that can be tried again; nothing half-done is saved. The states a talk or an attempt can be in: [states.svg](../figures/states.svg).

## Accepted when

The cases in [product.md](../product.md#acceptance) pass, and these tests, which failed or did not exist before:

| Behaviour | Tests |
|---|---|
| Damaged and newer files | `tests/test_storage.py` |
| One turn per message, lost answers | `tests/test_http.py`, `tests/test_web.py` |
| Budget, attempts, waits, daily limit | `tests/test_calls.py`, `tests/test_model_calls_and_settings.py` |
| Who may ask | `tests/test_http.py` |
| Every order of help events | `tests/test_help_states.py` |
| Prompts | `tests/test_prompts.py` |
| Page at all widths, failures, reduced motion | `tests/ui/check_ui.py` |
| Demo with every friend, double clicks | `tests/ui/check_demo.py` |

## Risks

| Risk | Answer |
|---|---|
| The recordings no longer fit the page | `check_demo.py` plays all five to the end |
| The look drifts | baseline pictures at two sizes |
| The live page breaks | a kept copy and one command back ([RELEASE.md](../../RELEASE.md#the-way-back)) |
| Prompts changed and the friend got worse | measure again before the numbers are published |

## Left out on purpose

A sandbox for programs, a system key store, streaming the friend's words, a formal model beside the tests, more AI services,
new problems, and new recordings. The reasons for the first four are in [decisions.md](../decisions.md).

## What happened

| Step | Result |
|---|---|
| Built, with tests | done in the files above |
| Five faults registered | [incidents.md](../incidents.md) |
| `./verify.sh`, page checks in Chromium and WebKit, demo with five friends | pass on 21 December 2026, on macOS |
| Help, personality and grader runs with the new code | done on 22 December 2026: [testing.md](../testing.md#measurements-with-real-models). The help was rewritten that day, and both versions were measured on problems no prompt was tuned on. The last level was settled after that and measured again, with all five friends |
| Response time | measured on 22 December 2026: 6.3 s on average, 7.6 s for 95 of 100. The target of 3.5 s is not met |
| Windows, a real phone, Firefox | open: Windows in CI; the phone by the owner after the push |
| Push and check of the live page | open: the owner |
