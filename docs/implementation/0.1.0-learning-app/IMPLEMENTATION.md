# Ducklet 0.1.0: implementation

Version 1.0, updated 21 December 2026. The bundle for this version: which requirement is built where, how it was accepted, and
where the sources disagreed. `manifest.json` lists the same for scripts. A new version gets a folder of its own.

| Requirement ([product.md](../../product.md#acceptance)) | Built in | Checked by |
|---|---|---|
| A1, A2: understand, plan | [flows/plan.md](flows/plan.md) | `test_code_steps.py`, `test_blame_and_hand.py` |
| A3, A6: write, with real help | [flows/write.md](flows/write.md) | `test_help_states.py`, `test_safeguards.py`, `scripts/leak_eval.py` |
| A4, A5, A15: trace, explain, lost answers | [flows/explain.md](flows/explain.md) | `test_session.py`, `test_http.py` |
| A7: no key, no network | `brain.MockBrain`, fixed lines | `test_always_answers.py`, `verify.sh` |
| A8: who may ask | `web.py` | `test_http.py` |
| A9: a program that misbehaves | `coderun.py` | `test_coderun.py` |
| A10: own problems | `codetests.py`, `codeapp.py` | `test_codelessons.py`, `test_code_requests.py` |
| A11, A14: kept, also when damaged | `files.py`, `store.py` | `test_storage.py`, `check_ui.py` |
| A12: practice | [flows/practice.md](flows/practice.md) | `test_practice.py` |
| A13: delete everything | `housekeeping.py` | `test_housekeeping.py` |
| A16: widths, engines, motion, keyboard | `ui/`, [design guide](../../design/README.md) | `check_ui.py` |

## Acceptance by way in

Looked at on 21 December 2026, on macOS, on the changes on top of `b4ee41c`, without a model.

| Way in | How | Result |
|---|---|---|
| The page, desktop and phone | `check_ui.py`, Chromium and WebKit | passed |
| The recorded demo, five friends | `check_demo.py`, Chromium and WebKit | passed |
| The API | `python -m pytest -q` | passed |
| The command line | `verify.sh`: start without a key, sample problems | passed |
| With a real model | help and personality runs, 22 December 2026 | done; 198 of 201 lines guided, 10 wrote code for the learner |
| Response time with a real model | `latency_check.py` | open |
| Windows; a real phone; Firefox | CI; by hand after the push | open |
| The public page | `live_demo.py check --browser` after the push | open |
