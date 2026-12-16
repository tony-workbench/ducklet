# Start here

Ducklet helps people learn to program without handing the thinking to an AI: the learner writes, traces and
explains the code; the friend asks, teaches only on other examples, and code decides what is right.

## 1 minute

Open <https://tony-workbench.github.io/ducklet/> on a laptop or a phone. Pick a friend (they say hello in their
own voice) and press the button with the yellow ring. You will see your plan acted out word for word, the tests
turn green, the code traced step by step, and the friend's thoughts fill in as you explain.

![Scan to open the live demo on your phone](docs/img/live-demo-qr.png)

## 5 minutes

| Step | Command or link | You should see |
|---|---|---|
| Install | `git clone https://github.com/tony-workbench/ducklet.git && cd ducklet && pip install -e .` | one package added, `cryptography` |
| Verify everything | `./verify.sh` | `ALL CHECKS PASSED (N)` |
| Run the app, no key | `python -m ducklet serve`, open <http://127.0.0.1:8765/> | the friend picker, then ten problems |
| Solve one | Problems → **Digit sum** → work a test by hand, say a plan, write it | "✓ All 4 tests pass" |
| Ask for the code | type "just give me the code" in the Write step | more help from the friend, never the code |
| Watch the video | [docs/ducklet-demo.mp4](docs/ducklet-demo.mp4) | the five steps with Mia, under three minutes |

## 15 minutes

- `src/ducklet/guard.py` and `src/ducklet/writing.py`: the checks every line of the friend goes through before it
  is said while you code (about 700 lines).
- `src/ducklet/session.py`, `merge`: a verdict on what you explained counts only with a quote of your own words
  that is really in your message, and not lifted from the lesson, the answer you were shown, or the friend's
  last line.
- `src/ducklet/actout.py`: your plan turned into code word for word, run on the tests, compared with the
  reference run value by value.
- `results/leak-report.json`: every line of the leak test with its three grades.

## What to check

| What | Where to see it | Command or test |
|---|---|---|
| Helps humans learn without replacing the thinking | the friend never writes your line; help rises only while you are stuck | `pytest tests/test_code_steps.py tests/test_guard.py` |
| The friend never gives the solution away | 0 of 154 leaks vs 5 of 154 on the prompt alone; the **Results** page | `./verify.sh` checks the README numbers against `results/leak-report.json` |
| Code decides, not the model | tests, act-out, predictions and explanation quotes are all marked by code | `pytest tests/test_session.py tests/test_trace.py` |
| Teaches when knowledge is missing | help level 3: the idea on a different tiny case, then a question | `pytest tests/test_code_steps.py -k teach` |
| Voice (ElevenLabs) | every friend line in the live demo is played in that friend's designed voice | `python tests/ui/check_demo.py` |
| Five distinct friends | a blind reader named the right friend 98 of 100 times | `results/persona-report.json` |
| Works for anyone, no key | live demo, and the app on built-in rules | `python -m ducklet serve --rules` |

## Required items

| Item | File |
|---|---|
| Source code, public | this repository |
| Demo video | [docs/ducklet-demo.mp4](docs/ducklet-demo.mp4) |
| Live demo | <https://tony-workbench.github.io/ducklet/> (`docs/demo/`) |
| How to run | [README.md](README.md), [docs/use.md](docs/use.md) |
| Licence | [LICENSE](LICENSE) (MIT) |

## Showing it in person

1. Put the live demo on the big screen and the QR code above on the table: anyone can follow on their own phone.
2. Pick Mia, press the ringed button through Understand, Plan and Write (about one minute), stop at "✓ All 4 tests
   pass", then trace and explain.
3. Everything replays from recordings, so it runs the same every time and needs no server or key.
   If the screen or browser fails, play `docs/ducklet-demo.mp4` from a laptop.
4. Start over: open `#pick` and choose a friend again.

MIT licence.
