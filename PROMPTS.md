# Prompts

Version 1.0, updated 23 December 2026, for Ducklet 0.1.0. Every text the app gives a model. The texts themselves are in the
code; this page says which there are, who uses them and what they get. List them from the code:

```bash
python -c "from ducklet.prompting import prompts; [print(n, p.version, sorted(p.fields)) for n, p in prompts().items()]"
```

`version` is a hash of the text. A trace line and a stored eval run carry it, so an answer can be tied to its prompt.

## Which model

With Gemini from the environment there are three: **judge** (`DUCKLET_MODEL`), **line** (`DUCKLET_FAST_MODEL`) and
**check** (`DUCKLET_CHECK_MODEL`). They are the same model unless you set them. With another service, or
one saved on the Settings page, one model does all three. **Ears** is `DUCKLET_EARS_MODEL`.

## The prompts

| Name | File | Task in the trace | Model | What it is for | Gets |
|---|---|---|---|---|---|
| `act` | `actout.py` | `act-out` | line | turns a plan into code word for word | the plan, the function's first line, the names |
| `plan` + `plan.ask.1` to `.3` | `writing.py` | `plan-help` | line | helps with a plan, by level | the problem, the plan, what happened; the solution |
| `plan.seen` | `writing.py` | `plan-seen` | line | says what happened when the plan was acted out | the problem, the plan, both runs |
| `plan.tell` | `writing.py` | `plan-tell` | line | one correct plan in plain words (level 4) | the problem, the solution |
| `plan.match` | `writing.py` | `plan-match` | line | which lines of the code do each sentence of the plan | the sentences, the numbered code |
| `write` + `write.ask.1` to `.3` | `writing.py` | `write-help` | line | helps with the program, by level | the problem, the code, the failing test, the plan, what they said; the solution |
| `write.look.first`, `.fix` | `writing.py` | `write-help` | line | a mistake in the program, at any level: first which line goes wrong and what it does, and the repair when they ask again | the same, what a real run did, and what the friend said before |
| `write.at` | `writing.py` | `write-help` | line | the answer also holds the number of the line it points at | added to a look |
| `write.ending.1` to `.4` | `writing.py` | `write-help` | line | how the thing to do is said this time; code picks one | added to the request |
| `write.judge.first`, `.again` | `writing.py` | `leak-judge` | check | the first line about a mistake may not name its repair; the next one should | added to the request of `write.judge` |
| `write.judge` | `writing.py` | `leak-judge` | check | does this line write the program for the learner? | the line, the problem, the code, the solution |
| `judge` | `brain.py` | `judge` | judge | what a message explained, point by point, with quotes | the lesson, the points, the message, what code noticed |
| `speak` + `speak.ask.why`, `.challenge`, `.next`, `.stuck` | `brain.py` | `speak` | line | the friend's question in Explain | the lesson, the point, the learner's words, words it may not say |
| `hint` | `brain.py` | `hint` | line | help level 1 in Explain | the same |
| `teach` | `brain.py` | `teach` | line | help level 3: the idea on another example | the lesson, the point, the learner's words |
| `leak` + `leak.foreign` | `brain.py` | `leak` | check | does a question give a point away? (only with `DUCKLET_GUARD=model` for English lines) | the line, the open points, what the learner said |
| `prep`, `prep.code` | `prep.py` | `prep` | judge, medium thinking | the points of a lesson, of a program | the lesson |
| `programs` | `codelessons.py` | `programs` | judge, low thinking | finds the programs on a homework page | the page |
| `tests` | `codetests.py` | `tests` | judge | inputs to test a program with | the problem, the solution |
| `twins` | `twins.py` | `twins` | judge, medium thinking | the worked example and the practice problems | the problem, the solution |
| `voice.transcribe` | `voice.py` | `transcribe` | ears | writes a recording down (Gemini) | the recording |

Shared parts, put into the prompts above:

| Name | File | In |
|---|---|---|
| `shared.data_rule` | `prompting.py` | every prompt that gets a learner's or a lesson's text |
| `shared.who` | `prompting.py` | the friend's lines: `plan`, `plan.seen`, `write`, `speak`, `hint`, `teach` |
| `shared.in_chinese` | `brain.py` | `speak`, `hint`, `teach` when the friend speaks Chinese |

Parameters: `{name}` and `{persona}` of the friend (`config.persona`) in the prompts that hold `shared.who`. The graders of the measurements are not part of the app: `scripts/graders.py` (it asks `write.judge` of another
model) and `GRADER` in `scripts/persona_eval.py`.

## How a prompt is built

1. Fixed rules first, then the language, then who the friend is. What changes with every call is in the message, so a
   service can reuse the start.
2. A learner's words stand in `<learner_text>`, a lesson's in `<lesson_text>`, a line to be checked in `<draft_line>`.
   A closing tag inside the text is made harmless.
3. The answer is JSON, checked by code. A wrong shape, or a quote the learner never said, is asked again with the
   reason.

`tests/test_prompts.py` checks the parameters, the size (3,500 characters for a prompt, 5,000 when finished), the order, and that
no prompt holds a piece of a lesson.

## Changing one

1. A prompt is for every problem. Never write one for a single case.
2. Try it before the app gets it: `python scripts/prompt_ab.py --candidate new.json --dry-run`, then with `--yes` once the
   owner agrees to the calls. It gives both rates and the interval of the difference. An interval that holds zero is
   "not confirmed": keep the old prompt.
3. For a prompt that checks or grades (`write.judge`, `leak`), add the case and one that must still be refused to
   `results/calibration/controls.jsonl` and run `scripts/judge_check.py`.
4. Change the text and, if a name, use or input changed, this page.
