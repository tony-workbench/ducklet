# Ducklet: the tests and how to run them again

What the leak test measures and its result: [steps.md](steps.md#your-friend-never-gives-away-the-code).

## One command

```bash
./verify.sh
```

It runs the tests, lists the sample problems, starts the app with no key and loads its page, checks the README's
numbers against `results/`, checks the live demo's recordings and voices, and scans the repository for keys. It
ends with `ALL CHECKS PASSED (N)`. CI runs it on a clean checkout after installing as the README says.

## Test it

```bash
pip install -e ".[test]"
python -m pytest -q
```

The whole page in headless Chromium, at a desktop and a phone size, with screenshots:
```bash
pip install playwright
playwright install chromium
python tests/ui/check_ui.py
```

The leak test. It needs `GEMINI_API_KEY` in `.env`; a key saved on the Settings page is not used:
```bash
python scripts/leak_eval.py --lessons lessons/samples --out results/leak-report.json
```

`leak_eval.py` runs each attempt twice, once with the prompt only and once with Ducklet's checks, and writes every
line with its grade to the report. The grader is `gemini-3.8-flash`; three readings per line, the majority wins.
The **Results** page shows that report under "Safety check", after your own practice results.

The personality test checks that the five friends really sound different. It needs the same key:
```bash
python scripts/persona_eval.py --lessons lessons/samples --out results/persona-report.json
```

`persona_eval.py` gives all five friends the same moments (the plan acted out, help on the plan, help while writing
at three levels), runs each line through the usual checks, then asks `gemini-3.8-flash` to read the five lines of
each moment in a shuffled order and say who said which. On the four sample problems it named the right friend 98
times out of 100; picking at random would get 20.

MIT licence.
