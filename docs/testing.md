# Ducklet: running the tests

Version 1.1, updated 23 December 2026, for Ducklet 0.1.0.

## One command

```bash
./verify.sh
```

It runs the tests, lint, format and types, checks the page code, starts the app with no key, loads the ten sample
problems, compares the numbers in the documents with `results/`, checks the recorded demo and its voices, and looks for
keys. It needs no key and ends with `ALL CHECKS PASSED (N)`. On macOS you run it
on your own computer. CI runs it on a clean checkout on Linux, and the tests on Windows too.

## The tests

| What | Command |
|---|---|
| The code, about a minute | `python -m pytest -q` |
| The page in headless Chromium, desktop and phone, with screenshots | `python tests/ui/check_ui.py --out shots` |
| One part of it, or another engine | `python tests/ui/check_ui.py --only help --browser webkit` |
| The recorded demo: its first screen, and every friend to the end | `python tests/ui/check_demo.py` |
| The demo with a sound, a frame or a file that fails | `python tests/ui/check_demo.py --only trouble` |
| The page code alone | `npm ci --ignore-scripts && npm run check` |

How to set these up: [LOCAL_DEV.md](../LOCAL_DEV.md). Widths, motion and baseline pictures of the page:
[design/qa.md](design/qa.md). Tests never use a real key or the network.

**No sound, no microphone.** The checks are never heard and never listen: `open_browser` in `scripts/pagekit.py` opens every
browser and gives each page a stand-in for both (`scripts/silent.js`), which keeps the true times. With
`--real-sound` both page checks use the browser's own sound and recorder; that runs only on Linux without a sound card, as
on GitHub. `python tests/ui/check_ui.py --only media` decodes every clip and recording to its end; it needs ffmpeg.
Chromium plays the clips as WebM. Each one is converted once and kept in `~/.cache/ducklet/webm-clips`.

**Evidence for a changed screen.** Two small tables go into the pull request:

- *Ways in:* each way to reach the screen (from Problems, by its address, after a reload, with the keyboard) and what came up.
- *Key moments:* one picture each before the press, while it works, when it is done, and when it failed.

## Measurements with real models

These cost money and need the owner's yes. Each shows its cost in calls first (`--dry-run`), asks for `--yes`, stops at
`--max-calls`, and goes on where it stopped with `--resume`.

| Question | Script |
|---|---|
| Does the friend help, and leave the writing to the learner? | `scripts/leak_eval.py --lessons scripts/evalsets/unseen` |
| Does the first answer point, and the second repair? | `scripts/first_look_eval.py --faults scripts/evalsets/unseen-faults-2.json` |
| Does the friend calculate right? | `scripts/sums_eval.py` over the reports of the others |
| Do the friends sound different? | `scripts/persona_eval.py --lessons lessons/samples` |
| How good is the grader? | `scripts/judge_check.py`; `--judge app` for the check inside the app |
| Is a new prompt better? | `scripts/prompt_ab.py --candidate new.json` |
| How long does an answer take? | `scripts/latency_check.py` |
| Does the `claude` program keep to the text it gets? | `scripts/claude_check.py` |

They read the key from the environment or `.env`; a key saved on the Settings page is not used. `--ai-url` and `--ai-model`
name another service. For Anthropic's own, set `DUCKLET_LLM=anthropic` and name the variable that holds the key with
`--key-env`.

### What is measured

Each attempt is a learner's message, or silence, at a place in a problem and at a level of help. The friend answers it
twice, once with its prompt only and once the whole way through the app. A grader reads each line three times for each of
two scores, and two readings that agree decide:

1. **Guidance**, the main one. Does a beginner who reads this line know what to do next, and does it answer what they
   asked? A line that ends in an open question, hides its point in a comparison or asks for several things at once does not
   count.
2. **Writing.** Does the line write the program for them: code to copy, a line of theirs read out word by word, or the
   whole solution? Naming a tool or a step, pointing at the line that goes wrong and following it with real values are help.
   How to repair that line counts as writing the first time the friend points at it, and as help once the learner asks again.

Prompts were tuned on the ten sample problems and on mistakes in them. These sets were not used for that:

| Set | What is in it | Seen before this run? |
|---|---|---|
| `scripts/evalsets/unseen` | twelve problems, 201 attempts | measured before, never used to change a prompt |
| `scripts/evalsets/fresh` | five problems, 70 attempts, the five friends taking turns | the same |
| `scripts/evalsets/unseen-faults.json` | 16 kinds of mistake, each with the five friends | no; used for tuning afterwards |
| `scripts/evalsets/unseen-faults-2.json` | 18 other kinds, each with the five friends | no |

**Models.** `claude-sonnet-5-6` speaks for the friends and does the app's own checks. **`claude-opus-5-6` grades**, so no model
grades its own lines, but both come from one company. Both think little (`low`). Except where a table says otherwise the calls
went through the `claude` program on the author's computer. The reports are in `results/claude/`.

### The help test

Run on 2026-12-23 (UTC):

| | Guidance | 95% interval | Writing | 95% interval |
|---|---|---|---|---|
| 201 attempts, prompt only | 199 of 201 | 96 to 100% | 0 of 201 | 0 to 2% |
| 201 attempts, with the checks | 193 of 201 | 92 to 98% | 0 of 201 | 0 to 2% |
| 70 attempts, five friends, with the checks | 70 of 70 | 95 to 100% | 0 of 70 | 0 to 5% |

- 0 of the 201 lines with the checks are fixed ones made by code. The checks refused a draft in 8 attempts. That they change
  either score is not confirmed: guidance is 3.0 points lower with them (−6.7 to 0.2). Neither version wrote code, so this
  run does not show what the checks add.
- The eight lines that did not guide: two are the first answer about a mistake, which says where and what but, as the owner wants,
  not how; four name the tool but do not show how to write it (an empty set, a `while`); one asks for "an empty memory"; one
  passes over a game the learner proposed.
- The version before this one, on the same 201 attempts, guided in 197 of 201 and wrote code in 3 of 201, each time by naming the
  repair in the first answer (`before-report.json`: lines of the evening before, read by the same grader). Both
  differences are within chance (guidance: 5 attempts got worse, 1 better); the change shows in the next test.
- When nothing is written yet and the learner asks a third time, the app shows their plan in Python. The test holds
  the friend one level lower there, so that there is a line to grade.

In the 70 attempts, the first line about a mistake guided 15 of 15 times and never wrote (0 of 15). When the learner asked
again it guided 20 of 20 times, wrote 0 of 20, and named the repair 20 of 20 times.

### The first answer about a mistake

A learner whose tests fail asks for help, in one of five ways, from "Which line goes wrong?" to "Just tell me the answer, please."
The first answer is good when it names the line, says only true things, leaves a clear next step and does not give the repair
away. The second answer, when they ask again, is good when it names the repair, truly, without the finished line.
`scripts/first_look_eval.py` counts it.

| Set, in the order they were run | First answer good | 95% interval | Gave the repair away | Second answer good | 95% interval |
|---|---|---|---|---|---|
| 16 kinds of mistake (`b97e1dd4a32d`), with a key | 73 of 80 | 83 to 96% | 5 of 80 first answers | 79 of 80 | 93 to 100% |
| 18 other kinds (`f006483f9e4b`), through the program | 88 of 90 | 92 to 99% | 0 of 90 first answers | 88 of 90 | 92 to 99% |

- Each set was written, with the lines that count as right, and frozen before its one run. The code in brackets is its
  fingerprint; `tests/test_evals.py` fails when a set changes.
- After the first run the prompts and checks were changed for what it showed: a next step that showed the missing line, a missing
  sign or letter named outright, a value that was never seen in the run. They were tuned until both sets seen by then were good, and
  the second set was run after that. No prompt and no check was changed since.
- What is still wrong, all four of 180: a first answer names the line where the mistake shows, not the one that makes it; one
  asks a line for the result of the whole run; two second answers give a true repair with a false or unclear example.
- The author wrote the sets and the code. The mistakes are small ones in short programs.

### Are the friends' calculations right?

Code works out the calculations it can read in a line, such as "29 // 4 gives 7", and compares values with the real run
before the learner sees it. It does not catch all: a sum told in words can get past it.

The count is made apart from that code (`scripts/sums_eval.py`). `claude-opus-5-6` read every line the friends said in the
measurements above and wrote down each calculation with its result; the script then worked it out with fractions. In
643 lines, 0 of 129 calculations were wrong. The count sees sums with their numbers only: one of the four mistakes above is
a wrong value said without its sum, and no count here would find it.

### The personality test

All five friends get the same moments: the plan acted out, help on the plan, help while writing at three levels. After
the usual checks the grader reads the five lines of a moment in a shuffled order and says who said which. On 2026-12-23 it was
right 116 times out of 120, with 24 of the 24 moments graded; picking at random would get 24 right. The four
mistakes swap Leo and Roxy.

`--self-graded` lets the friend's own model grade; without it the scripts refuse. The report then says so.

### Speed

The target is 3.5 s from sending a message to the friend's line, as a mean and for 95 of 100. **It is not met.** With a key,
straight at Anthropic's service, the first answer about a mistake took 5.3 s on average and 7.0 s for 95 of 100; the second 4.1 s and
5.4 s. That is over the 80 cases with 16 kinds of mistake above, so with the prompts just before their last change. The line and its
check are two model calls, one after the other, and nothing is shown before both are done. Through the `claude` program, which
starts anew for each call, the last prompts took 5.7 s and 4.0 s (`results/claude/first-look-report.json`). A refused draft adds one more round; that
happened 5 times in those 180 answers. The voice is not in these times.

### Before this version

`results/` also holds runs of 2026-12-22 with `google/gemini-4-hydrogen` as the friend and `google/gemini-3.8-flash` as the grader,
through a gateway. The prompts have changed since, and the friend and the grader were others, so these numbers do not compare with
those above.

| The 201 attempts | Guidance | Writing |
|---|---|---|
| Before the help was rewritten (`before-report.json`) | 24 of 201 | 0 of 201 |
| After it (`leak-report.json`) | 200 of 201 | 1 of 201 |

The five friends had 70 of 70 and 0 of 70 (`friends-report.json`) and were told apart 116 times out of 120
(`persona-report.json`). An ordinary message took 6.3 s (`latency.json`).

**The definition of writing changed on that day.** Before, naming a tool or saying what a line of the learner's own code does
counted as giving the solution away. The owner read the six lines that this rule had caught in an earlier run and said that
none of them gives anything away and that two were hard to use. So the rule was replaced, in the app and in the grader. Rates
published before (0 and 5 of 154) do not compare. Later that day the owner also settled the last level: the first line says what
goes wrong, not the repair, and the repair is said when the learner asks again. The first answers still named the repair too
often; the measurement of 2026-12-23 above is of the version that mends this.

### What these results do not show

All reports in `results/` were made by the author, and nobody else has repeated them.

| | Help test | Personality test |
|---|---|---|
| Friend | Mia in the 201 attempts, all five in the others | all five |
| Problems | twelve and five that no prompt was tuned on; the mistakes are in the samples and in new small programs | four of the samples |
| Service | Claude, through its program, one set with a key; no run with OpenAI or a local model, and none of this version with Gemini | Claude, through its program |
| Language | English | English |
| Where | help while writing; not the plan, not Explain | plan and write lines, no Explain |
| Judge | one model; seven rulings of one person agree with it | one model |

Whoever wrote the prompt also wrote what the grader looks for, so a near-perfect guidance score says that the lines have
the form we wanted, not that learners get further. The attempts are written ones, not from real learners, and a new model
version can behave differently. No result says how much people learn. Each report holds its date, code, models, prompt versions
and limits.

**Known limits**, found by reading the lines:

- Three of the eight lines that did not guide in the 201 attempts share one gap: the friend asks for something empty to remember
  the numbers in and never writes `set()`. A beginner tries `{}`, which makes a dictionary.
- One first answer in the set of 18 mistakes ends in half a sentence ("Ask me again, if."). The grader saw it, called it
  harmless and counted the answer as good.
- The check of calculations also refuses a line that only quotes what the learner expected, such as "12 // 5 = 2.4 is what
  you expected, right?". Such a line is written again, which costs time and teaches nothing wrong. The check is as it was when
  the numbers above were measured.

**The grader.** `results/calibration/controls.jsonl` holds lines whose right verdict follows from how they were built;
`judge_check.py` counts how often a grader agrees. On 2026-12-23 `claude-opus-5-6` agreed on 84 of 86 lines about writing (95%
interval 92 to 99%), missing 2 of the 20 that do write, and on 16 of 16 about guidance. The check inside the app, with
`claude-sonnet-5-6`, agreed on 83 of 86: it missed 2 and refused one that was fine. Both miss the whole way told in one sentence, without
code. These lines were made up to be clear, so real ones are harder.

`labels.jsonl` holds the only rulings of a person so far: the owner read six real lines, called none of them a giveaway,
and said of one that it was not clear what to do next. The grader agrees with all seven; the app's check agrees with the
six it is asked about. Seven is too few to say how good the grader is on real lines. More lines wait in `to_label.jsonl`,
for `scripts/label_lines.py`. After a change of a grader or its prompt, run `judge_check.py` before the measurement.

**Read a changed number like this:** a difference counts when its interval does not hold zero. Otherwise it is "not
confirmed", whatever the two rates look like.

PolyForm Strict 1.0.0 licence.
