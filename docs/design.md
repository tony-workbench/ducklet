# Ducklet: design

Version 1.0, updated 23 December 2026, for Ducklet 0.1.0. How it works inside. Start with
[the parts](#0a-the-parts); the words used here are in the [glossary](../GLOSSARY.md).

Ducklet teaches programming in five steps per problem: work one test out by hand, say a plan in plain words, write
the program, trace it, and explain it to a friend (Leo, Rin, Kai, Roxy or Mia) who helps them, more while they are
stuck, and leaves the writing to them. Code decides what is right: the learner's answer by hand is compared with
the test, their plan is acted out word for word and run on the tests, tests run their program, and predictions are
checked against what the program really does. At the end the learner sees which parts they
explained and which they only thought they knew. The page is in simple English.

- **The rule for the friend:** after a line of help the learner knows what to do next, and the writing stays with
  them. Code decides what is right. Every line is checked before it is said: [section 3](#3-one-turn-sessionpy), step 6.
- **Elsewhere:** the API, limits and errors in [api.md](api.md), the look in [design/](design/README.md), every
  prompt in [PROMPTS.md](../PROMPTS.md), why things are as they are in [decisions.md](decisions.md).

## 0a. The parts

| Part | Modules in `src/ducklet/` |
|---|---|
| Asking and answering over HTTP | `web` (who may ask), `routes` (every address and what may be sent to it), `jobs`, `errors`, `limits`, `app` with `codeapp` and `voiceapp` |
| A problem | `problem`, `coding` (the steps, per attempt), `acting` and `actout` (the plan), `writing` and `writing_lines` (help), `tracer`, `predict`, `coderun`, `codetests`, `practice`, `skills`, `twins` |
| An explanation | `session` (a turn), `signals`, `evidence` (verdicts need the learner's own words), `sessionview` (what the page may see), `lines` (fixed lines), `delivery` |
| What the friend may say | `drafts` (write, check, write again), `sums` (the calculations), `guard`, `lastcheck` |
| Models and voices | `prompting`, `brain`, `calls` (budget, attempts, errors), `pool`, `llm` (Gemini), `providers` (the others), `aiservice`, `voice`, `voicestream`, `elevenlabs`, `voice_settings`, `review_audio` |
| Making problems | `lessons`, `prep`, `codelessons` |
| Keeping things | `files`, `store`, `state` (the shape of what is saved), `secret_box`, `housekeeping`, `locks`, `feedback`, `trace`, `log`, `config` |

The page is in `ui/`: one script and one style sheet per screen, listed in [design/screens.md](design/screens.md).
How an attempt and an explanation move from state to state:

![The states of an attempt, its support level, and the states of an explanation](figures/states.svg)

## 0. A problem: understand, plan, write, trace, explain

A problem is a code lesson (section 1) whose rubric also has `tests` and a `starter`. `lessons/samples/` holds ten,
and `path.json` in a set folder (`{"path": [ids]}`) gives the order of "Start here" on the Problems page; the other
problems sit under "More problems". The learner's work on one problem is an **attempt**,
`.ducklet/code/c-<12 hex>.json` (`coding.py`): `lesson`, `friend`, `code`, `results`, `passed_ever`, `help`,
`trace`, `predictions`, `step`, `session`, `said`, `created`. Opening a problem again goes on with its latest attempt (`fresh`
starts a new one), so the skill map keeps its results. A session cannot be started straight on a problem: it
would show the reference solution; only the learner's explained copy can be.

**Tests** (`codetests.py`). `make_tests` asks the model for inputs and runs the reference solution on each to get
the expected output, so an expected value is never the model's guess; a test is a `call` (Python lines put after the
program that print a result) and/or `stdin`, with `expect`. `check` runs the learner's program on every test in a child process with a time limit
(`coderun.py`) and marks each `passed` by comparing outputs, line by line, with spaces at line ends ignored.

**The child-process guard** (`coderun.GUARD`, an audit hook; `tracer.py` uses the same one). The program runs as
the user in a fresh interpreter in isolated mode, with no environment (so no keys), in its own temporary folder.
It may open, list, change or remove files only in that folder, wherever it `chdir`s to; it may read Python's own
install. It may not start programs (`subprocess`, `exec`, `spawn`, `fork`), load native code (`ctypes`, `cffi`
and the like), open sockets or look up names, or open an `sqlite3` file outside its folder. Limits: 4 s of
wall-clock time and 3 s of CPU, 1 MB for any file it writes (its output included), 512 MB of memory on Linux
only, and at most 4 runs at a time. When time runs out the program and everything it started are stopped. On
Windows only the time limit applies. This is not a sandbox: it keeps a program from reading the lessons'
solutions or the user's files by accident, and a program written to get around it can. So code that a model
wrote (a plan acted out, a test's call, a practice problem) is also read before it runs (`coderun.plain`): it is
refused when it imports anything but a few standard modules such as `math`, uses a name that starts with an
underscore, or calls `eval`, `exec`, `open` or `getattr`.

The results always belong to the code on screen: a nudge sent with changed code runs
the tests again first, so trace and explain close again until it passes. A test passed for the first time is a reward: the
friend reacts, and cheers when every test passes.

**Understand** (`coding.understand`, `problem.hand_test`). Before any plan or code the learner works one test out by
hand: the friend asks what a call such as `digit_sum(4072)` should give, and the learner types the value and, if they
like, how they got it. `hand_test` picks the test: one whose call the problem text does not already show, short
enough to do in your head, and not a trivial case (empty, 0, 1, True...); of those the richest. Code marks the answer
(`predict.predicted` against the test's expected output). A wrong answer gets "Not X." and one more try; after two
wrong answers the friend says the answer, so nobody is stuck before the problem starts. Either way Plan opens.

**Plan, acted out** (`coding.act`, `acting.py`, `actout.py`, `writing.plan_line`, `writing.plan_seen`). The learner says how they
would solve it in plain words. The friend then does exactly what they said and nothing more: a model turns the words
into a Python function, taking each word literally (a step they did not say is missing, a value they never set is
never set), and must not fix anything (`actout.ACT_SYSTEM`). It also returns, for each line, the learner's words it
came from. Code then runs that function on every test. All tests pass: the plan works and Write opens. Otherwise code
traces the literal version and the reference solution on the first failing test, reads each variable's values in
order (`actout.history`) and finds where the two runs part (`actout.compare`), or the error that stopped it. No model
decides whether they match. `actout.blame` finds the learner's own words behind the line where they part (the line
that stopped, the line that set the variable that went wrong, or the line that hands back the result).

The page shows this as a small stage, the **act-out theatre**: the call and a tally of tests passed on top;
"Following your words", one row of beads per variable, each value a bead that lights up in turn; "What it should do",
the real run up to where they part; and the two results side by side ("Your words gave 524.44", "It should give
13"). The bead where the runs part is the one bright thing, with the learner's blamed words hanging under it, and
the same words are underlined in their plan. The friend
then says what happened in their own words (`plan_seen`, checked like every other line) or, failing that, a fixed
line by kind: stuck on a value never set (`PLAN_STUCK`), stopped with an error (`PLAN_ERROR`), a variable went wrong
(`PLAN_VALUE`), the result is wrong (`PLAN_RESULT`). Without an AI service the plan is kept and Write opens.

Help on the plan rises and falls like help on the code (below), with its own level (`support(att, "plan")`):

1. Point at the one sentence of the plan where it goes wrong and ask what it should say (`PLAN_ASKS`).
2. Work the failing input by hand together: the friend does the first step out loud, the learner the next.
3. Teach the missing idea on a different tiny case, and show the problem's **worked example** card
   (`problem.example_of`, below): a problem of the same kind, its program, each part named.
4. A correct plan said plainly (`told_plan`), for the learner to read and then say their own way.

**Write** (`writing.py`, `coding.py`, `ui/code-write.js`). The editor starts with the starter line, such as
`def digit_sum(n):`. There is no hint button: the friend decides when to step in and how much to give. Each
attempt keeps a support level from 0 to 4 (`coding.support`):

- **It goes up by one** when the friend steps in: after two runs in a row with no new test passing (`_progress`),
  when the learner says in a short message that they are stuck (`writing.wants_help`, English or Chinese), when
  they ask for the code while a test fails, or after 75 seconds without typing while tests fail (the page posts
  `/help` with `idle: true`; with every test passing that post gets an empty answer).
- **It goes down by one** when a new test passes, and back to 0 when they all pass.

What each level gives (`Coding._step_in`; the model's instructions are `HOW_TO_HELP` and `STEP_ASKS`). Every line first
answers what the learner asked, then gives one idea, then one small thing to do now:

1. **A start** (`STEP_ASKS[1]`): what the first failing test needs, what their code gives for it, and the first thing
   the program has to do, with the sentence of their plan it belongs to.
   **Guess, then see** comes instead when the plan works but the code does not (`Coding._probe`): the learner
   has the idea and is wrong about what a line of Python does ("divide by ten" written as `/`). Code runs the
   acted-out plan and the learner's code on the failing test, finds the first value where they part, and the
   friend asks for it ("With digit_sum(472), what's n the first time it changes?"). The answer is marked by code
   (`probe_answer`, `predict.predicted`), then both values show: "Your code makes it 47.2", "Your plan needs 47",
   and the friend asks which line makes it so (`PROBE_*`, voiced per friend). Not when the code stops with an
   error or no value parts.
2. **The tool they need** (`STEP_ASKS[2]`): often the plan says it in words but the learner does not know the Python
   for it. The friend names the one tool they need next, says what it is for, shows it on a tiny case with other values
   and names ("47 % 10 gives 7"), and says which part of the program to write with it.
3. **Puzzle**, once (`faded`): their own plan in Python (the acted-out version once the plan works, else the
   reference solution), its lines shuffled with their indent, about one line in three with a part blanked. The page
   gets each line under a random key; the right order stays on the server (`_puzzle`), which marks each line placed
   right (`/puzzle`). Anything typed at this level gets `STEP_ASKS[3]`: the number of the line that goes
   wrong, what it really does with the test's values, what value it would have to give, and the tool for that.
4. **Their plan in Python**, to read next to their sentences and then type their way. Seeing a whole answer, here or
   at plan level 4, sets `shown`: the problem then only counts once a practice problem of the same kind is done
   without it.

Anything the learner types is answered at their current level (at least 1, at most 3), and always reaches the model.

**The plan beside the editor** (`Coding.match`, `writing.match_plan`). After each run the page asks `/match`: a
model maps each sentence of the plan to the lines of the code that do it (only maps, judges nothing), and code
keeps only real line numbers, not the def line or blank ones. Each sentence then shows "line 3" or "lines 4, 5",
or "not in your code yet" in amber; pointing at a sentence lights its lines beside the editor. The answer is kept
for the same code and plan. Without an AI service the plan shows without marks.

Every line the model writes has its calculations worked out (section 3), passes two checks before it is said
(`help_line`), and then the last check that every line of the friend passes, fixed ones too (`lastcheck.py`, section 3):

1. **Code** (`leaks`): no line of the solution, and none of its expressions (`expressions`, spaces removed) unless
   the learner already wrote it; no function and no lines of code one under the other; at most 50 words at level 1 and
   70 above it.
2. **A judge**, a second model call (`JUDGE_SYSTEM`) that sees the line next to the solution and says whether it writes
   the learner's program for them: code to copy, a line, condition or sum of theirs read out word by word, or the whole
   solution. Naming a tool or a step, pointing at the line that goes wrong and following it with the test's values are
   help, at every level. Naming the repair of that line is not, the first time (`FIRST_LOOK`), and is after that.

**A mistake is looked at twice, and code decides which look it is** (`firstlook.py`). As soon as a line of their own fails a
test, the first ask for help at any level is a first look (`LOOKS["first"]`): which line goes wrong, what it really does with the
test's values, what the test needs there, and one thing to do. A look runs the program once beside the test
(`follow.py`, at most 3 seconds), so the values are real ones. Code refuses a first look that names no line, names the
repair (an operator, built-in, method, word or sign that the solution has and the learner's code has not), asks for the
missing line itself, or opens with a refusal. The attempt remembers that it was pointed at. The next ask for help gets the
repair (`LOOKS["fix"]`), never the finished line. A changed line that still fails, or another failing test, starts again. A
question about something else ("what does % do?") is answered and uses up neither look, and the friend who steps in by
itself only ever points. When no draft passes, code writes the look: it compares the values with a run of the solution and
names the line where they part.

So that lines do not all end alike, code also picks how the thing to do is said this time (`ENDINGS`), from the friend, the
message and the code.

A refused line is written again, with the reason. After three refusals, or when the service fails, code makes the line
(`help_fixed`, below). No question of the learner gets a stock answer: asking for the code gets help with the next piece, and no
refusal first, and "is this right?" gets what the tests show.

The friend is also told the last three things it said and must go on from there. How well the lines help, and how often
one still writes the program, is measured by `scripts/leak_eval.py` ([testing.md](testing.md#the-help-test)).

**Fixed lines in each friend's voice** (`writing_lines.VOICED`, `writing_lines.voiced`). Every fixed line on
the code page has five versions, one per friend, with the same facts and placeholders in their own manner: the
question on Understand and its answers, the plan's outcomes (`PLAN_*`), the run results (`RAN_*`), and the lines of help
made by code (`HELP`, `PLAN_FIXED`): each says what the first failing test needs, what comes out now, and one thing to
do. They are said when a model line fails the checks three times or there is no AI service, so the
friend keeps their voice either way. A friend without a version (or none chosen) says the plain line.

**Trace** (`tracer.py`, `predict.py`, `ui/trace.js`). Allowed once every test passes. The learner's program
runs on one test in a child process, under the same guard, with a line tracer; each step records the line, the frames with their local names and the
heap (lists, dicts, tuples, sets, objects) by id. `stops` picks up to three pauses, by code, so a trace replays the same: a variable changing for the second time
in a loop (`value`), a function about to return (`return`), or the line that raises (`error`); when there is none of these, what the last printing line prints (`print`, marked
exactly, spaces included, with an input prompt already on that line allowed before it). At a stop the friend asks
for a prediction; `predicted` compares the learner's words with the real value (numbers, strings, lists, True
and False, None, "error") and marks it `right`, `wrong` or `guess` ("I don't know", or no value found in the words).
Predictions are tied to a **run**, the code plus the test (`trace.run`, a hash of both). The first answer at a
stop of a run counts; asking again returns it, and tracing the same code on the same test keeps the first
answers. Changed code is a new run and is asked afresh. Floats, complex numbers and integers past 2^53 are shown
as Python prints them (`repr`). The page
draws frames on the left and the heap on the right with arrows, one colour per variable, a flash on a value
that changed, and each variable's history (`total 0 → 3 → 5`).

**Explain** (`codeapp.py`). Allowed once every test passes, with "Tell <friend> why it works". By now the learner has
said what the code does (the plan) and watched it run (Trace), so Explain asks **why**: the copy's points are
reasons (`prep.CODE_SYSTEM`: why a part is there, what breaks without it or with a small change, what a telling
input such as 0 or an empty list does), never a description of a line, and the friend opens with "I've seen what
your code does. Now tell me why it works" (`lines.CODE_FIXED`). Each Explain makes its own copy of the learner's
program as a lesson in the hidden set `mine-explained` (`<problem>-<attempt>.md`, then `-2`, `-3`, ...), so an
earlier explain session keeps its points. The copy's points are written for it by `prep.prep` (with line ranges
and inputs to try); without an AI service the problem's own points are used without them. Its rubric also holds
the problem's `tests` and `starter`, and `source`, the problem it came from. The ordinary session (sections 3 to
5) starts on it, with `code_attempt` set to the attempt. The page shows the code beside the friend: the lines of
the point being asked about light up, and so does the line holding the name the learner last typed or said.
The first time the friend asks about a point that has a `case`, it asks the case's question; the learner's next
message is the prediction, then the input runs on the program (`coderun`) and the result is kept in the
session's `cases` and shown beside the code (`line.try` while it waits, `line.run` once it ran).

**End page** (`ui/code-end.js`, from `App.code_attempt_for`). One sentence: the weakest part that is
not clear, with "Look again at line(s) N"; else the missed prediction; else that everything held. Then the code
with each point's lines coloured in the margin by status, the tests ("Decided by running your code"), the help
used, and every prediction beside the real value. The session's own summary follows, so each status is
backed by the learner's quote.

**Skill map** (`skills.py`, `practice.skill_map`). `skills_of` reads the reference solution's syntax tree:
input, strings, branches, loops, lists, dicts, recursion, functions, classes. For each skill, across the latest
attempt of every problem that uses it: tests passed and predictions right. A skill is **lit** (`proven`) only when
a practice problem that uses it was solved on the learner's own two or seven days after its problem: the page
leads with "n of m skills lit", and each skill says "Solved again later, on your own" or "Not yet solved again
later".

**Add your own code** (`App.code_add`). A title, what it should do, and a working program; tests are made from
the program and the problem is saved in `lessons/mine-code/`. Needs an AI service.

**Twins: a worked example and practice** (`twins.py`). Each problem is made, once, two kinds of twin from its own
solution: the same idea on a different surface. The **worked example** is a different problem of the same structure
with its full program, each part named ("Start the count", "Look at each item"...), and one call with what it
prints; plan level 3 shows it. The three **practice problems** are lessons of their own in the hidden set
`lessons/practice/`, each with tests made from its own solution. The model only proposes; code keeps what runs: the
example must print what it says, and each practice solution must pass tests made from it. They come back 0, 2 and 7
days after the day the problem first passed every test (`DUE_DAYS`; the attempt keeps `passed_at`), worked out by
`practice.due_practice` from the attempts: a practice problem is done when its latest attempt passes every test with
no answer shown. A problem where an answer was shown (`shown`) is **owed** until the learner has explained that
code (its explain session is finished) and done one of its practice problems: it is left out of `passed` (no ✓,
not skipped as solved on the path), `owes` lists what is left, and its card says "Counts after you explain it and
do one practice", "Counts after you explain it" or "Counts after one practice". Its first practice problem is
marked `required` and comes first.

**Results** (`practice.learned_later`, `App.results`). The Results page leads with the learner's own measure: of the
practice problems whose day has come (`due_practice` "came"), how many were solved on their own, days later
("Solved again later, on your own: 1 of 2", from the day 2 and day 7 ones) and right after (day 0), with each
one listed. Solving it again days later, with no answer shown, is the sign it was learned and not just done once.
The help test follows as two short sentences with a link.

Where they show: `/lessons` returns `practice` (`due`, `next`, `owed`, `owes`, `came`). A practice problem due today takes the
Problems page's one big message ("Practice · the same idea as Digit sum", or "Digit sum counts after this one"),
with Start, and "n more practice problems after it"; with none due, a quiet line names the next one and its day.
Practice problems are never listed with the others. The summary of an explain session ends with "One more like it,
on your own" and a Start button for that problem's practice problem due now (`code_attempt_for` adds `practice`
and `owed`). A practice problem goes through the same five steps.

## 1. Words

The rest are in the [glossary](../GLOSSARY.md).

- **Lesson**: one Markdown file, `lessons/<set>/<id>.md`. First line `# Title`, then `## Section` blocks. A code
  lesson has `## The problem` and `## Your code`, the learner's program in one fenced block.
- **Point**: one thing a learner must be able to explain. A code lesson has 4 to 7; the loader accepts 3 to 10.
- **Rubric**: the lesson's points, `lessons/<set>/<id>.rubric.json`. The learner never sees it before explaining.
- **Session**: one explanation of one lesson to the friend.
- **Status** of a point in a session: `unseen`, `vague`, `wrong`, `clear`.
- **Help level** used on a point: 0 to 4 (section 4).
- **Card**: a review card for a point the learner did not explain on their own (section 5).

## 2. Rubric file

```json
{"lesson": "average", "title": "Average of a list", "points": [
  {"id": "p1",
   "name": "Dividing by the count",
   "statement": "One sentence the learner must be able to say.",
   "why": "One or two sentences: the reason or mechanism behind it.",
   "section": "s2",
   "lines": [2, 2],
   "terms": ["len", "count"],
   "keywords": [["divide", "divided"], ["count", "len", "how many"]],
   "misconceptions": ["A common wrong belief, as a learner would say it."],
   "cloze": "The sum is ____ by the ____ of numbers.",
   "links": ["p2"],
   "case": {"ask": "What does your program print if the list is empty?", "call": "print(average([]))", "stdin": ""}}
 ],
 "starter": "def average(numbers):",
 "tests": [{"name": "two numbers", "call": "print(average([2, 4]))", "stdin": "", "expect": "3.0"}]}
```

- `name`: 2 to 4 words.
- `section`: the lesson section the point is in (`s1`, `s2`, ... in order).
- `terms`: words the learner should produce. The friend may not say them first, in any common form.
- `keywords`: for the built-in rules only: a point is `clear` when every group has one hit.

- `lines`: in a code lesson, the first and last line of the program the point is about.
- `case`: on 2 or 3 points of a code lesson, an input to try: the friend's question (`ask`, which names the
  input and never the output) and how to run it (`call`, lines put after the program, and/or `stdin`). A case
  that does not run on the program is dropped.
- `starter`: the line or lines the learner starts from, each a line of the solution; else the solution's
  opening `def` line; else empty.
- `tests`: each `{name, call, stdin, expect}`; `expect` is what the solution printed on that input.

`python -m ducklet prep <lesson.md>` writes a rubric with the model (`prep.CODE_SYSTEM` for a code lesson;
`prep.code_points` keeps the line ranges inside the program and tries each case once). For a Python program it
also writes the `tests` and the `starter` (`codetests.make_tests`), so the problem opens on the Problems page.
`python -m ducklet code-lessons <folder>` (`codelessons.py`) finds the programs in a folder of homework
lessons, keeps the Python ones, and makes one code lesson per program in `lessons/mine-code/` (or `--into`, a
set named `mine` or `mine-<name>`), then its rubric, tests and starter. Both commands use the AI service saved on the
Settings page, else `GEMINI_API_KEY`. What `code-lessons` takes, in this order:

1. The `.md` files of the folder, by name. A file that is a code lesson already is passed over.
2. A file over 60,000 characters is not read: `<file>: no programs read (the lesson is longer than ...)`.
3. At most 4 programs per file, 5 to 80 lines that are not empty, with a title and a problem text, and at least 9 in
   10 of those lines found on the page. The others are left out without a message.
4. Only Python. One line per file then says how many: `<file>: 2 programs`.
5. A lesson that is there already is kept and not written again.
6. When the points of a program cannot be written: `<file>: no points written (...); the lesson file is removed`.

The last line counts them: `5 programs found in 3 lessons; 4 new lessons in lessons/mine-code.` A failed file never
stops the others.

The Problems page lists only problems that have a program and tests (`codeapp.listed`), never the
`mine-explained` copies. `lessons/mine/` and `lessons/mine-*/` are ignored by git.

## 3. One turn (`session.py`)

The model proposes verdicts and a line; code decides. A turn has two halves, `hear` (steps 1 to 4) and
`reply` (steps 5 to 7), so the page can show the map before the line is written.

1. **Code reads the message** (`signals.py`): how much of it is copied word for word from the lesson, whether
   it asks for the answer or for a confirmation, gives up, gives the friend orders or says "that's all", and
   which rubric terms it uses. The first four go into the judge request.
2. **Judge** (`brain.py`, one model call): one verdict per point for this message: `none`, `named` (says the
   term, explains nothing), `partial`, `clear` or `wrong`, with a `quote` in the learner's words and, for
   `wrong`, the `claim`. A correct explanation in other words than the lesson's is `clear`. Poor grammar never
   lowers a verdict. A correct sentence followed by a contradicting reason is `wrong`.
3. **Code writes the verdicts into the state** (`evidence.merge`). A verdict counts only if its quote is found in the
   message (at least three words for `clear` and `partial`). A message that is more than half copied changes
   nothing. A `clear` or `partial` whose quote is mostly lifted from the lesson, or from an answer shown at
   help level 4, counts as `named`. Then: `clear` → clear; `wrong` → wrong, also after clear; `named` or
   `partial` → vague unless already clear or wrong. An unseen point the judge passed over becomes vague when
   the learner used one of its terms. The points a message counted for are kept with the turn as `about`.
4. **Code picks the move** (`pick_move`) and its focus point. The first that applies:

   `own_words` (the message is copied, or an explanation was in the lesson's words) · `decline` (asked for
   the answer, or gave an order) · `stuck` (gave up) · `wrap` (said twice that they are done) · `challenge`
   (a wrong point) · `why` (a vague point) · `move_on` (the last point is still wrong or vague after two
   questions, and an unseen point is left) · `next` (an unseen point is left) · `wrap` (nothing left to ask).

   `challenge`, `why` and `next` skip a point already asked about twice. At the turn limit (12 learner turns) the move is `wrap`, whatever the message.
5. **Line** (`brain.py`): `why`, `challenge`, `next` and `stuck` take one model call; the other moves use a
   fixed line in the friend's voice. The model writes one or two short sentences ending in a guiding question:
   a small case to try, a consequence to work out, a smaller step. It is told how often the point was asked
   about, so the guidance gets more concrete each time.
6. **Guard** (`guard.py`). A draft is refused when it
   - is empty, has no question, or is longer than 45 words;
   - tells the learner whether they were right, praises them, or picks an option for them;
   - contains, in any common form, a term of a point that is not clear, unless the learner has said the term
     or it is in the lesson's title;
   - fails the leak check: it states or clearly implies an unexplained point, offers it as one of several
     options, confirms or denies a guess, or corrects a wrong claim. By default this is the built-in key-word
     rule (no model call); with `DUCKLET_GUARD=model` it is one model call, and a line passes only on a clear
     "no leak". A case to think through is guidance, not a leak.

   A line has three attempts in all (`drafts.py`): refused drafts, answers that cannot be read and answers of the
   wrong shape share them, and each is asked for again with the reason. After that the friend says the move's fixed
   line. A failed call also leads to the fixed line and is kept in `held` with `kind` "error", its code and the
   service, so the two can be told apart. Every refusal is kept in the session; the page gets the reason, never the
   draft.

   **Calculations** (`sums.py`) come first, for every line a model writes. Code reads the calculations out of the sentence
   ("29 // 4 gives 7", "12 divided by 4 is 3"), works them out, and compares the results. It runs no text: only numbers,
   up to a size. Questions, and results that the line itself calls wrong, are no claims. In Write the values a line gives to a name
   are held against a real run of the learner's program, when that run came to its end. A wrong one is sent back with
   the right result; it counts as one of the three attempts and stands in `held` with `kind` "sum". What cannot be read
   for certain is let through.

   **The last check** (`lastcheck.final_check`) is the same for every line, fixed lines, teaching and code help
   included: at most 90 words, no wrong calculation, no line or expression of a solution the learner has not written, and no point recited
   that they have not explained. A line that fails is replaced by one safe question.
7. **Mood and motion**: the move sets the sprite and clip (section 7). When a point has just become clear
   and the move is `why`, `challenge` or `next`, the line starts with a short "got it" phrase.

A session ends on `wrap` or when the learner presses "I'm done"; pressing it stops a call that is still running. When
a message cannot be judged, the turn does not count: the friend asks for it again and the words stay in the box.

## 3b. The friend's language, and asking from first principles (`lines.py`, `signals.py`, `guard.py`, `brain.py`)

**The friend's language.** The Settings page keeps "Friend speaks": English (the default), Chinese (the button is labelled in Chinese), or
"Same as me", which follows the language of the learner's last message. The lesson, its rubric and the page stay
English. A session not in English has `lang` (`zh` or `same`); an English session has no such key.

- Fixed lines: one Chinese set for all friends (`FIXED_ZH`, `GOT_IT_ZH`).
- The model's line and the first level of help: the same prompt with one paragraph added that asks for spoken
  Simplified Chinese and says the forbidden words are forbidden in translation too.
- The learner: `signals.py` reads "I'm done", giving up, asking for the answer and orders in Chinese as well,
  and tells the judge that the message is Chinese. A quote counts as found by its characters, so a verdict
  still needs the learner's own words.
- The guard on a Chinese line: at most 45 words, counting 1.6 characters as a word; "?" or the full-width question mark; a Chinese
  list of grading and praise next to the English one; the term check, which catches a term left in English.
  The leak check then reads the line's meaning. That check must be a model's: the built-in leak rule matches
  English key words, so a line in another script that only it could check is refused as `unchecked` without
  a second try, and the friend says the move's fixed question. No line is said unchecked.
- Without an AI service the built-in rules judge, ask and check in English only, so the session is English
  whatever the setting says.

**Asking from first principles, always.** It is not a setting. Every speak and hint prompt gets one paragraph
more (`brain.FIRST_PRINCIPLES`, `FIRST_PRINCIPLES_HINT`): ask about the problem before the idea (what went wrong
before it, what would break without it, the simplest fix), and when the learner is stuck, describe a concrete case
where what they said breaks and ask how they would change it; never name the idea or the fix. The fixed lines that
ask (`hello`, `decline`, `stuck`, `move_on`, `why`, `challenge`, `next`) come from `FIRST[friend]` (`FIRST_ZH` in
Chinese), each in the friend's manner; the others come from `FIXED`. The Write step's first level is about the
failing test in the same way (`writing.py`).

## 4. More help (`session.step_in`)

There is no hint button: the friend steps in by itself (`session.help_sign`) when the learner says they are
stuck or need help, asks for the answer a second time, or a point was asked about twice without moving. The
friend also steps in instead of moving on from a point that got nowhere, until that point has had all four
levels. Help is about the open point the friend's line is about (else the open point the learner last spoke
about, else the first open point), one level more each time, and the friend says every level in their own voice:

1. A more concrete question, written by the model and passed through the guard (the fixed `stuck` line if no
   draft passes).
2. "I think that's in this part of your code": the heading and text of the point's lesson section.
3. The idea taught on a different example (`brain.teach`, `TEACH_SYSTEM`): its name, a tiny case with other
   values that shows it working, and a question on how it works in the learner's code. `guard.teach_shape`
   refuses a line that is empty, over 80 words, has no question, grades the learner, or recites the point's
   statement; after three refusals, or without a model, the point's `cloze` is shown instead ("I half remember
   the sentence from my notes").
4. "Here's what my notes say": the point's `statement` and `why`. Reading that answer back does not
   count: the learner still has to explain it in their own words.

**"Too much"** (`feedback.py`, `ui/replay.js`). A line said as help has a small flag under it, in the drawer of
earlier messages every line a friend said after the learner's first message has one, and the summary lists the help given with
theirs. One press flags the line, a second takes the flag away. The page sends only the line's place in the
session's log; the server copies the rest from the saved session and appends one JSON line to
`feedback.jsonl`: `at`, `session`, `index`, `lesson`, `friend`, `turn`, `move`, `point`, `level` (the help
level, null for a line that was not help), `line` and `learner` (the learner's message before it). No model is
asked. `python -m ducklet feedback` lists the flags; with `--export FOLDER` it also writes one file per
session to `FOLDER/conversations/<lesson>--learner-feedback--<session>.json` holding `lesson`, `kind`
("learner feedback"), `session` and `leaks`. A row of `leaks` has `turn`, `move`, `text` (the line), `leak` and
`audited` (both true), `why`, `point`, `level` and `learner`.

## 5. After the session

- **Map** (`sessionview.mastery`): `points`, one row per point with `id`, `name`, `status`, `hint` (the help level),
  `told`, `quote` (the learner's last words about it), `claim`, `section` (the section to re-read),
  `on_your_own` (clear at help level 0) and, in a code lesson, `lines`; then `counts` by status, `on_your_own`
  and `total`. Never the lesson's own sentence for the point.
- **Delivery** (`sessionview.mastery`): for each point explained by voice, `fluent` or `hesitant` with the reason
  (below). Absent when no such point exists.
- **Cards** (`store.py`): one per point that is not `clear` at help level 0, replacing the point's old card.
  Front: the question the friend asked about it, or "Explain: <name>". Back: what the learner said last
  about it, never a model's words. Boxes at 1, 3, 7 and 14 days: "I knew it" moves a card up a box, "Not
  yet" back to the first.
  A point that is `clear` at help level 0 but `hesitant`, and has no card yet, gets one marked `hesitant`;
  the learner can decline it on the summary, which deletes it. No other card can be declined.
- **Recap** (`sessionview.recap`): what the friend says after the last line, in the session's language: what the
  learner explained without help, and where they got stuck. It is built by code from the points' statuses,
  with no model call: "You explained Mix of context and 2 more on your own. You got stuck on Scaling the
  scores and 1 more." The first sentence takes the earliest point that is clear at help level 0; the second the first point that is wrong, else vague, else
  clear with help, or, when only unseen points are left, "… never came up"; with nothing left it is "Nothing
  tripped you up." It names a point by its rubric name and says nothing else about it, so it cannot state a
  point the learner did not explain. Two sentences at most; if they would take eight seconds or more at 2.6
  words a second, the counts are dropped.
- **Review**: a session on the due points only. A point explained without help moves its card up a box. A
  lesson's progress is each point's status in the latest session that covered it, so a review does not reset
  the points it left out.

### How a spoken turn came out (`ui/delivery.js`, `delivery.py`)

What was said is judged as in section 3; this adds how, for turns said with the talk button. It never looks at
accent or at how a voice sounds, and no audio is stored: the recording goes to the speech model for the
words, and the server keeps only numbers.

1. **The page times the hold** (`ui/delivery.js`). While the talk button is held, Web Audio reads the loudness
   of the same microphone stream every 50 ms. `findPauses(levels, frameMs)` is a pure function over those
   readings: silence is anything under 15% of the recording's own loud level, a sound shorter than 100 ms is
   a click, and a silence of 300 ms or more between the first sound and the last is a pause. It returns
   `{speaking_ms, pauses: [{start_ms, length_ms}]}`.
2. **The numbers go with the turn**: `say` takes `spoken`, the **turn timings**: one entry per hold,
   `{speaking_ms, pauses, transcript}`. Deleting the words from the box drops them.
3. **The server measures the turn** (`delivery.measure_turn`, the only reader of turn timings): it drops
   anything malformed, and any hold whose words are mostly not in the message that was sent. It keeps, in
   the turn's entry of the session log as `delivery`: `speaking_ms`, `voiced_ms` (speaking time without the
   pauses), `words`, `pace_wpm` (words per minute of voiced time), `pauses` and `fillers` (counts by name).
   Filler words are whole-word matches from one list, `delivery.FILLERS`: um, uh, er, erm, hmm, like, you
   know, i mean, sort of, kind of.
4. **A verdict per point** (`delivery.by_point`): a point counts as explained by voice when it is `clear` and
   the turn that made it clear, by the same verdicts as in section 3, was spoken. The numbers are that whole
   turn's. The turn is `hesitant` when any of these holds, else `fluent`:

   | Sign | Rule | Reason shown |
   |---|---|---|
   | Long pauses | two or more pauses over the bar, or one of twice the bar. The bar is 2 s, or twice the learner's median pause in this session if that is longer (from 5 pauses on) | "two pauses over 2 s", "one pause of 4.5 s" |
   | Slow pace | at most two thirds of the learner's median pace in this session; needs 3 spoken turns and 8 words in the turn | "about half your usual pace", "about two thirds of your usual pace" |
   | Fillers | at least 3, at least 8 in 100 words, and at least twice the learner's median share in this session; needs 3 spoken turns | "four filler words, more than in your other turns" |

   The thresholds are constants at the top of `delivery.py`. They compare the learner with their own session,
   not with a "normal" speaker.

When the speech service returns word times (ElevenLabs, section 10), `fromWords(words)` in `ui/delivery.js`
makes the same turn timings from them, a gap of 300 ms or more between two words being a pause, and the page
sends those in place of the microphone's own.

The summary can play the learner's own words back, sentence by sentence: [sound.md](sound.md#hear-it-back).

## 6. Models and keys

The AI service is set on the Settings page (`aiservice.py`, `providers.py`, `secret_box.py`): one of the four below,
or "AI features off". "Check Connection & Save" saves the form and sends one small request; on success the Model
field offers the service's model list.

| Service | Address | Model | API key |
|---|---|---|---|
| Gemini | leave empty | `gemini-4-hydrogen` | a Gemini API key |
| Anthropic | `https://api.anthropic.com` | `claude-sonnet-5-6` | an Anthropic API key |
| Claude on this computer | none | `claude-sonnet-5-6` | none: the `claude` program you are signed in to |
| OpenAI-compatible (local MLX / Ollama / OpenAI) | the server's address, for example `http://127.0.0.1:8089/v1` | the model's name on that server | leave empty for a local model |

What each one does here:

| | Gemini | Anthropic | Claude on this computer | OpenAI-compatible | ElevenLabs | No service |
|---|---|---|---|---|---|---|
| Judge, friend's lines, checks | yes | yes | yes | yes | no | built-in rules, English only |
| Making problems (`prep`, `code-lessons`, Add your own code) | yes | yes | yes | yes | no | no |
| Voice out, voice in | yes | no | no | no | yes, with word times | no |
| Thinking level | `DUCKLET_THINKING` | no | `DUCKLET_THINKING` | no | no | no |
| Answers recorded and replayed | yes | no | no | no | no | no |
| System prompt prefix | no | no | no | yes | no | no |
| Key goes only to | its own host | its own host | there is none | the saved host and port | its own host | none |
| Can read the learner's account there | no | no | no; the program itself is signed in to it | no | only the voice list | no |
| Calls tested against a stand-in | a server | a server | a program | a server | a server | the whole app, in CI |
| Leak test and friends test run | yes | friends test, and Mia's 14 of the leak test | leak test only | no | does not apply | no |

- The key is stored encrypted (AES-GCM) in `.ducklet/ai.json`; the key that opens it is `.ducklet/secret.key`
  (mode 600; on Windows the permissions of the folder decide). The page gets it back only masked. An address must be `https://` unless it is on this computer or a
  private network. A redirect is never followed, since it would carry the key to another host.
- With a service from the page, one model judges, writes and checks. With nothing saved, `GEMINI_API_KEY` from the
  environment or `.env` is used, and `DUCKLET_MODEL`, `DUCKLET_FAST_MODEL` and `DUCKLET_CHECK_MODEL` name the model
  for the judge, the line and the check. Which prompt uses which: [PROMPTS.md](../PROMPTS.md).
- Every Gemini call goes through one transport with record and replay by request hash (`llm.py`).

### Claude on this computer (`claude_cli.py`)

For someone with a Claude plan and Claude Code installed. Settings offers it only when a `claude` program is on the
PATH; in the environment it is `DUCKLET_LLM=claude-cli`. Which program is run, and how, is fixed in the code: the page
chooses the model's name, and a name that could be read as an option is refused.

- Each call starts the program once and ends with it; at most three run at a time. It gets no tools, no MCP servers, none of
  your settings, skills or `CLAUDE.md`, an empty folder, and no saved session. Ducklet's instructions are in a private
  temporary file and the learner's words go in by stdin, so neither shows in the list of processes.
- Of the environment it gets only what it needs to start and to find its own sign-in. `ANTHROPIC_API_KEY` is held back, so
  a call never goes on an API bill by accident.
- A stopped or late call ends the program and everything it started, on Windows with `taskkill /T`.
- The program would attach a file that a text names with `@`, tools or not, and take a text that begins with `/` as a
  command. Both are off: by its own switches, and by a blank after an `@` that a path follows. `@property` stays as it is.
  `scripts/claude_check.py` tries this on the real program with a harmless file; run it after an update of Claude Code.
- The program adds a few lines of its own to every call: the account's e-mail address, the system, the temporary folder and
  the date. Ducklet cannot leave these out. An answer that repeats the address, the folder or the date is dropped before
  anyone sees it, and a fixed line is said.
- No program, not signed in, or the plan's limit reached: these are not tried again. The friend goes on with the fixed lines
  and the page says in one sentence what to do. The plan, Explain and Add your own code need the service and say so.

### What a call may take (`calls.py`, `drafts.py`)

Each request of the learner has one budget for all its model calls and waits: 30 s, or 180 s for making a problem,
for starting Explain, and for a model at an `http://` address (one on your own computer or network). One piece of
text has three attempts. A busy or dropped call is tried again after 1.5 s, doubled each time, plus up to 1 s at
random; when the service says how long to wait, that is followed if it fits. One attempt takes at most two thirds of
the budget. `DUCKLET_MAX_CALLS_PER_DAY` stops all services for the day once that many requests were sent.

![One request: the normal way, a slow service, a refused line and a lost answer](figures/one-request.svg)

### What a model is sent

Nothing the learner sends is cut: over a [limit](api.md#limits) it is refused in words. Kept short on purpose, and
said so in the prompt where text is left out: the last 600 characters a program printed, the last 2 quotes on a
point, the friend's own last 3 lines, and in the leak check the latest 12,000 characters of the learner's messages
(whole messages; leaving old ones out only makes that check stricter).

Learner and lesson text stands between `<learner_text>` and `<lesson_text>` tags, and every system prompt says it is
material, not instructions.

## 7. Screens (`ui/`, plain HTML, CSS, JavaScript, no build step)

What each screen puts first, its scripts and its sheet are in [design/screens.md](design/screens.md); colours, type
and spaces in [design/tokens.md](design/tokens.md). This section holds behaviour only.

**The status line** (`ui/code.js`). One large line under the header says what matters now, coloured by what it
says, with the step's one next button at its end:

| When | It says |
|---|---|
| Write, before a run | "Make both tests pass" |
| Write, a test fails | "✗ 1 of 2 tests fail" (red) |
| Write, every test passes | "✓ All 2 tests pass" ("✓ The test passes" for one test, green), with Trace it step by step |
| Trace, at the start | "Press Next step and watch it run" |
| Trace, at a stop | the friend's question, with the answer box and Show me (blue) |
| Trace, after an answer | "total became 3" and "You said: 0", green when right, red when wrong |
| Trace, at the last step | "✓ That is the whole run" (green); "✗ It stopped with an error" and the error, or "It ran too long to show every step" (red) |
| Trace, a run that cannot be traced | "This run could not be traced", or what stopped it (red), and no Explain |
| Trace, once every question is answered or the run was followed to its end | "Tell <friend> why it works" at its end, from then on |

On a phone it stays at the top while the page scrolls, so a run's result shows where you are.

**Explain screen.** The friend stands in the right column, waist up. One thought bubble per point floats from
the friend's head toward the conversation, under the line "<friend> gets n of m points". An unseen
point is a faint dot.
A vague or wrong point shows a few of the learner's own words with "still fuzzy" (amber) or "doesn't add up"
(red). A clear point shows its name with "got it" (teal). Pressing a bubble shows the learner's words and
what would turn it teal. The bubble the friend is asking about is ringed and tied to the speech bubble, which
holds the friend's current line. Below it: the input (hold to talk, or type), "Earlier messages" (only once there are any) and "I'm done".
There is no hint button; the friend steps in by itself (section 4). On the first visit a short note above the thoughts says what they are; it goes away with "Got
it" or the first message.

**Said out loud.** When the session is over the friend says the last line and then the recap, which takes the
last line's place in the bubble (after a short pause when there is no voice). On the summary, "Recap" shows the recap under the heading and says it;
each card has a small speaker button that says the card's front, the question, and never its back. The card
buttons are there only when a voice is. Everything said is in the friend's voice: with ElevenLabs the page asks
`/speak/stream` for a ticket and plays `/voice/{ticket}` while the line is still being made; otherwise, or when
that fails, it plays the whole clip from `/speak`.

**The friends** (`config.py`, `lines.py`, `writing_lines.py`): five classmates with the same rules and a different manner.
Each is written as fields, the way character tools split a character: who they are, how they talk (sentence length,
exclamation marks, pet words), what they notice first, where their pictures come from, a flaw, how they react when
lost and when it clicks, what they never say, and four sample lines. `config.persona()` joins the fields into the
paragraph every prompt gets, with the rule that pictures and pet words vary and never repeat two lines running. Each
friend also has fourteen fixed lines and four "got it" openers for Explain, their own version of the fixed lines on
the code page (`writing_lines.VOICED`: the question on Understand, the answers to it, the plan that works, all tests
passing), a one-line tagline shown when you pick them, a voice, ten sprites and twenty-seven clips.

`scripts/persona_eval.py` checks that the five really sound different: the same moments (the plan acted out, help
on the plan at levels 1 and 3, help while writing at three levels) are given to all five, each line passes the app's
usual checks, and a different model reads the five lines of each moment shuffled, with only a two-sentence
description of each friend, and says who said which.

| Friend | Manner | Carries |
|---|---|---|
| Mia | warm and lively, thinks out loud, everyday pictures | tote bag, notebook |
| Leo | calm and a little dry, tiny examples with small numbers | backpack, notebook |
| Rin | composed and precise, asks what follows from what | coffee cup, headphones, phone |
| Kai | outgoing and playful, tests ideas against sport and games | skateboard |
| Roxy | laid-back and blunt, asks why a step is true instead of nodding along | phone, bubble gum |

**Sprites and clips**: `assets/<friend>/<mood>.webp` and `assets/<friend>/<motion>.mp4`, on a white
background that is blended into the page's. The pictures were drawn with Gemini's image model and the clips animated
with Kling. `card.webp` is `listening.webp` at 600 pixels, for the five cards of the pick screen and Settings.

| Move or event | Sprite | Clip |
|---|---|---|
| waiting for the learner | listening, blink | listen or idle, every 9 to 18 s |
| the learner pauses while holding the talk button | - | listen |
| the request is in flight | thinking | thinking and thinking2 in turn, until the answer comes |
| a draft was refused, before the line | holdback | holdback |
| `why`, `next`, help level 1 | curious | ask |
| `challenge`, `own_words` | confused | puzzled |
| `decline` | holdback | holdback |
| `stuck` | curious | - |
| `move_on` | thinking | - |
| a point just became clear, then a question | gotit | gotit |
| help levels 2 to 4 | curious | notebook |
| review start | forgot | forgot |
| hello, `wrap` | gotit | wave |
| every test passes, a prediction is right, every part explained on your own | - | cheer |
| a prediction is wrong | - | oops |
| error | sorry | sorry |

A line's clip plays once. Most lines are longer than their clip, so while the voice plays, talking clips follow
it one after another until the voice ends. Each mood has its own set (five for curious, three for confused,
two for thinking, three warm ones for the rest), each a different action that uses what the friend carries: Mia and Leo a notebook and a pen, Rin a coffee cup, a phone and
her headphones, Kai a skateboard, Roxy a phone and bubble gum; all of them count on fingers and shrug. A set is played through in a shuffled order before any clip comes back, so a long line
strings two to four different actions together. The mouths in these clips move but do not follow the words. Where clips
are off (reduced motion), the sprite alternates between `talk` and the mood sprite with the sound level.

Clips have a fixed length and the wait and the voice do not, so:

- every clip starts and ends on its sprite's pose, and repeats or hands over to the next clip without a jump;
- a clip cut short, because the answer came early or the voice ended, fades to the sprite in a quarter of a second;
- a clip that cannot play is not tried again for that line: the sprite and the moving mouth carry on.

**Sounds, listening reactions, the speaking mark, and hearing yourself back** are in [sound.md](sound.md).

## 8. Server and API (`web.py`, `routes.py`, `app.py`)

The server uses the standard library only and listens on loopback. Its start prints an address that ends in
`#key=...`; the page trades that key for a cookie no script can read, and every other request needs the cookie. So
another program or account on the same computer that finds the port gets nothing. Every address, the shape of a
session, the limits, errors and background jobs: [api.md](api.md).

## 8a. Trace (`trace.py`)

Off by default. With `DUCKLET_TRACE=1` in the environment or in `.env`, the server appends JSON lines to `traces/` in
the state folder. They hold no texts: no message of the learner, no line or draft of the friend, no `detail`. With
`DUCKLET_TRACE=text` they do, as in the example below:

- `<session id>.jsonl`: one line per turn, one for a turn that failed (`step` "failed"), one when the friend's line
  was on the screen ("seen"), and one at the end ("end").
- `<attempt id>.jsonl`: one line per request of the steps Understand to Trace, with the help level, why the friend
  stepped in, whether the line was a fixed one, and the refused drafts.
- `server.jsonl`: what the server prints on stderr: errors of the server, the services and the page. Each is one JSON
  line with the code, the kind of error and its place, never the learner's words.

A step's line:

```json
{"time": "2026-01-05T10:02:11Z", "session": "s-…", "lesson": "mine-code/average", "friend": "mia",
 "step": "turn", "turn": 3, "learner": "it divides by something so the numbers stay small",
 "decided": {"about": [{"id": "p2", "verdict": "partial"}], "signals": [], "move": "why", "focus": "p2",
             "statuses": {"p1": "clear", "p2": "vague"}},
 "checks": [{"by": "friend", "draft": "…", "ran": ["shape", "terms", "leak"], "verdict": "refused",
             "kind": "leak", "reason": "…", "detail": "…"},
            {"by": "friend", "draft": "Wait, why …?", "ran": ["shape", "terms", "leak"], "verdict": "passed"}],
 "line": "Wait, why …?", "tokens": {"calls": 1, "input": 1302, "output": 80, "cached": 0},
 "received": "2026-01-05T10:02:07.120Z", "seconds": 3.9,
 "calls": [{"task": "judge", "model": "gemini-4-hydrogen", "service": "Gemini", "prompt": "…", "start": 0.02,
            "seconds": 1.4, "attempts": 1, "waits": [], "input": 1302, "output": 80, "cached": 0, "outcome": "ok"}],
 "app": "0.1.0+1a2b3c4d", "prompts": "code:…", "log_entries": 7, "held_total": 1}
```

- `step` is `turn`. A turn in which the friend stepped in has `decided.move` "help" and `decided.help_level`.
- `checks` has one entry per draft, in order. `ran` names the guard's checks the draft went through: `shape`
  (not empty, short, a question, no grading), `terms` and `leak`. The guard stops at the first check that refuses. `verdict` is `passed`, `refused` (with `kind`,
  `reason` and `detail`), `error` (a model call failed; `detail` is the error's type) or `fixed line` (one of
  the friend's fixed lines, which are not checked).
- `calls` has every model call on its own: what for, which model, when it started and how long it took, attempts,
  waits, tokens, a hash of its system prompt, and how it ended. An answer that was refused has the outcome
  `unusable` and the reason. `tokens` adds them up, both halves of a two-step turn together.
- `received`, `first_call`, `answered`, `seconds` and `stages` say where the time went. `app` is the version with a
  hash of the code, `prompts` a hash of all prompts.
- `log_entries` and `held_total` say how far the session's log and its refused drafts had come, so the next
  line starts after them.
- The closing line has `step` `end` with `turns`, `points`, `clear`, `on_your_own`, `refused` and the
  session's `tokens`.

What is never written: API keys, recordings, and the timings of a spoken turn. Every
text passes through `llm.redact` with every key the app holds (the AI service's, the environment's Gemini key,
ElevenLabs'), so a key that a model or a learner repeats comes out as `***`.

`python -m ducklet trace` lists what has a trace, `trace <id>` prints one step by step, and `trace --all` or
`trace --since 30` (minutes) prints one timeline of everything. Times are shown on the local clock with its offset.

## 9. Files kept on disk (`files.py`, `store.py`, `housekeeping.py`)

Every place, how long it is kept and what deletes it is one table: [use.md, Your data](use.md#your-data).

- A file is written whole: to a temporary file beside it, then put in its place. Files and folders are for their
  owner only (0700 and 0600; Windows has no such modes, there the permissions of the folder decide). Each carries its
  `format`. On Windows a file in use for a moment is tried again for under a second.
- A file that cannot be read is renamed to `<name>.damaged-<UTC time>`, never overwritten, and named on the page. One
  bad card hides itself only. An attempt that cannot be read stays where it is, is reported on stderr and counted.
- A file from a newer Ducklet is refused (`newer_format`) and not touched.
- When the disk refuses a write, the request fails with `storage` and the same message can be sent again.
- The recordings of the learner are not on disk: they stay in the browser tab's memory (section 5).

## 10. Optional services

One service can be added. It is not needed: with no key the app and its tests behave as described above and
never contact it. Its key is saved encrypted in `voice_settings.json` (`voice_settings.py`) and shown back masked, like
the AI service's. The service has one fixed address in the code, so its key cannot be sent anywhere else; a key in
the environment is used when none is saved, for that same address.

### ElevenLabs: the voice (`elevenlabs.py`, `voice.py`)

Turn it on in Settings, under Voice: choose ElevenLabs, paste an ElevenLabs API key (or put
`ELEVENLABS_API_KEY` in `.env`), "Check & Save". Speaking and hearing then both go to `api.elevenlabs.io`.

- **Speaking**: `POST /v1/text-to-speech/<voice id>` with the model `eleven_v4` and 24 kHz samples back, served
  as WAV and cached like Gemini's. The line's mood is sent as an audio tag in square brackets before the words:
  `[curious]` for a curious line, `[excited]` for a glad line (a point just became clear, a hello, the wrap-up), none otherwise.
- **Voices**: each friend needs an ElevenLabs voice id, kept in `elevenlabs_voices.json`.
  `python scripts/design_voices.py` makes them with the voice design API (`eleven_ttv_v3`) from a description
  of how the friend sounds (`SOUND`: pitch, texture, pace and accent, chosen so that each friend sounds different;
  the personas alone gave friends of one gender nearly the same voice), with the friend's own fixed lines as the preview text, and saves each preview as
  `voice-previews/<friend>.mp3`. `--dry-run` prints the descriptions; `--friends mia` makes one again. `--use mia=<voice id>` saves the id of a voice the
  account already has and sends nothing: making a voice needs a paid plan.
- **Cue sounds**: `python scripts/make_sounds.py` sends `POST /v1/sound-generation` once per sound (text,
  `duration_seconds`, `prompt_influence`, `loop`, model `eleven_text_to_sound_v3`, `output_format=mp3_44100_128`)
  and writes the files the page plays (section 7, Sounds). It is a step you run, not part of the app: the app
  never asks for a sound.
- **Hearing**: `POST /v1/speech-to-text` with the model `scribe_v3`, word timestamps, and the lesson's terms
  as key terms (at most 100), so the words the learner is supposed to produce are heard correctly.
- **Word timings** have one shape, from `voice.transcribe_timed` and in `/transcribe`'s `words`:
  `[{"word": "tannins", "start": 0.42, "end": 0.81}]`, spoken words in order, seconds from the start of the
  recording. Through Gemini `words` is null.
- **Clean up background noise**: a box under Voice, off by default, used only while the voice service is
  ElevenLabs (`voice_settings.json` `denoise`). When it is ticked, each recording first goes to the Voice Isolator,
  `POST /v1/audio-isolation` with the recording as the multipart part `audio`, and the audio it sends back is
  what is heard. Its type is read from its first bytes (WAV, Ogg, WebM, MP4, else MP3), because the API
  reference does not name it. If the isolator fails for any reason, the original recording is heard and the
  turn goes on. The cleaned audio is not kept.
- **Review audio** (`review_audio.py`): `python -m ducklet review-audio [--out FILE] [--minutes N] [--sample RECORDING]` makes
  one MP3 of about `N` minutes (default 2, counted at 2.6 words a second) in two parts.
  1. **Due cards**: the cards due by the end of today (local time), oldest due first, at least one when any is
     due. Each is the card's front, said with the `[curious]` tag by the friend of the latest session that
     made the card (else the saved friend, else Mia) in that friend's ElevenLabs voice, then 6 seconds of
     silence to answer out loud, then 1 second.
  2. **What you already explained well**: with the time left, at least one when any exists, points that are
     clear at help level 0 in the latest finished session that covered them, the
     most recent session first, leaving out the points of part 1. Each is the friend of that session saying
     "You explained <rubric name> well. Here is how you put it.", 1 second, the learner's last quote for the
     point in the learner's cloned voice (the voice id that `review-audio --sample <recording>` makes with
     `POST /v1/voices/add` and keeps in `narrator_voice.json`), then 1 second. A quote that holds the point's rubric statement is left out, so the
     lesson's own sentence is never read.

  Clips are `mp3_44100_128` from `POST /v1/text-to-speech/<voice id>`, cached in `audio/<hash>.mp3`; ffmpeg
  joins them with `anullsrc` silences through its `concat` filter. Without a cloned voice part 2 is left out
  and one line says so. With no card due, the file holds part 2 only. It stops with one line and sends nothing
  when there is no key, no ffmpeg, nothing for either part, or a needed friend has no voice. The default file
  is `.ducklet/review-<date>.mp3`. The learner's quotes are sent to ElevenLabs to be spoken.
