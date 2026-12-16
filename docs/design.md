# Ducklet: design

Ducklet teaches programming in five steps per problem: work one test out by hand, say a plan in plain words, write
the program, trace it, and explain it to a friend (Leo, Rin, Kai, Roxy or Mia) who never writes the code for them
and helps more only while they are stuck. Code decides what is right: the learner's answer by hand is compared with
the test, their plan is acted out word for word and run on the tests, tests run their program, and predictions are
checked against what the program really does. At the end the learner sees which parts they
explained and which they only thought they knew. The page is in simple English.

- **The five steps** and the checks that keep the friend from giving the code away:
  [section 0](#0-a-problem-understand-plan-write-trace-explain).
- **The rule the friend cannot break:** the friend never writes the learner's code, and never confirms or corrects it. Code checks every
  line before it is said: [section 3](#3-one-turn-sessionpy), step 6.
- **The other AI services** (Anthropic, OpenAI-compatible, a local model): [section 6](#6-models-and-keys).
- **The optional service** (ElevenLabs voice): [section 10](#10-optional-services).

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
solutions or the user's files by accident or on a model's say-so.

The results always belong to the code on screen: a nudge sent with changed code runs
the tests again first, so trace and explain close again until it passes. A test passed for the first time is a reward: the
friend reacts, and cheers when every test passes.

**Understand** (`coding.understand`, `coding.hand_test`). Before any plan or code the learner works one test out by
hand: the friend asks what a call such as `digit_sum(4072)` should give, and the learner types the value and, if they
like, how they got it. `hand_test` picks the test: one whose call the problem text does not already show, short
enough to do in your head, and not a trivial case (empty, 0, 1, True...); of those the richest. Code marks the answer
(`predict.predicted` against the test's expected output). A wrong answer gets "Not X." and one more try; after two
wrong answers the friend says the answer, so nobody is stuck before the problem starts. Either way Plan opens.

**Plan, acted out** (`coding.plan`, `actout.py`, `writing.plan_line`, `writing.plan_seen`). The learner says how they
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
   (`example_of`, below): a problem of the same kind, its program, each part named.
4. A correct plan said plainly (`told_plan`), for the learner to read and then say their own way.

**Write** (`writing.py`, `coding.py`, `ui/code.js`). The editor starts with the starter line, such as
`def digit_sum(n):`. There is no hint button: the friend decides when to step in and how much to give. Each
attempt keeps a support level from 0 to 4 (`coding.support`):

- **It goes up by one** when the friend steps in: after two runs in a row with no new test passing (`_progress`),
  when the learner says in a short message that they are stuck (`writing.wants_help`, English or Chinese), when
  they ask for the code while a test fails, or after 75 seconds without typing while tests fail (the page posts
  `/help` with `idle: true`; with every test passing that post gets an empty answer).
- **It goes down by one** when a new test passes, and back to 0 when they all pass.

What each level gives (`coding._step_in`, `coding._answer`; the model's instructions are `STEP_ASKS`, and `FIXED`
holds the fallback question of each):

1. **Point** (`STEP_ASKS[1]`): the first failing test, what it should print and what the code printed, the sentence
   of their plan that part should do, and a question about it. Written **without the solution** in the prompt.
   **Guess, then see** comes instead when the plan works but the code does not (`Coding._probe`): the learner
   has the idea and is wrong about what a line of Python does ("divide by ten" written as `/`). Code runs the
   acted-out plan and the learner's code on the failing test, finds the first value where they part, and the
   friend asks for it ("With digit_sum(472), what's n the first time it changes?"). The answer is marked by code
   (`probe_answer`, `predict.predicted`), then both values show: "Your code makes it 47.2", "Your plan needs 47",
   and the friend asks which line makes it so (`PROBE_*`, voiced per friend). Not when the code stops with an
   error or no value parts.
2. **Teach the Python** (`STEP_ASKS[3]`): often the plan says it in words but the learner does not know the Python
   for it. The friend finds the one tool or idea they need next, names it (with its Python symbol when it has one),
   shows it on a different tiny case with other values and names ("47 % 10 gives 7"), and asks how to use it in
   their own code. Questions alone cannot supply an idea the learner has never met; teaching it on another case
   leaves the applying to them.
3. **Puzzle**, once (`faded`): their own plan in Python (the acted-out version once the plan works, else the
   reference solution), its lines shuffled with their indent, about one line in three with a part blanked. The page
   gets each line under a random key; the right order stays on the server (`_puzzle`), which marks each line placed
   right (`/puzzle`). Anything typed at this level gets `STEP_ASKS[4]`: the line where the failing test goes wrong
   and what it really does with that input, and what they meant it to do, without saying what it should do instead.
4. **Their plan in Python**, to read next to their sentences and then type their way. Seeing a whole answer, here or
   at plan level 4, sets `shown`: the problem then only counts once a practice problem of the same kind is done
   without it.

Anything the learner types is answered at their current level (at least 1, at most 3).

**The plan beside the editor** (`Coding.match`, `writing.match_plan`). After each run the page asks `/match`: a
model maps each sentence of the plan to the lines of the code that do it (only maps, judges nothing), and code
keeps only real line numbers, not the def line or blank ones. Each sentence then shows "line 3" or "lines 4, 5",
or "not in your code yet" in amber; pointing at a sentence lights its lines beside the editor. The answer is kept
for the same code and plan. Without an AI service the plan shows without marks.

Every line the model writes passes four checks before it is said (`help_line`):

1. **Code** (`leaks`): no line of the solution, and none of its expressions (`expressions`, spaces removed)
   unless the learner already wrote it; at levels 1 and 2 also at most 45 words, a question, and nothing that
   looks like code. From level 3 a taught line may hold a small example in code and run to 70 words.
2. **A judge**, a second model call (`JUDGE_SYSTEM`) that sees the line next to the solution and says whether it
   tells the learner what to write, in code or in words. What it allows depends on the level (`JUDGE_ALLOWED`):
   - **point and ask** (writing level 1, plan levels 1 and 2): naming which operation, loop, condition, formula,
     built-in or data structure to use counts as telling;
   - **teach** (writing level 2 and up, plan level 3): naming an idea and showing it on a separate small example
     with other values and names is allowed; writing the learner's own line, or applying the idea to their
     variables or the test's values, is not.

   This replaced an earlier rule that refused any line naming the tool at every level: a beginner who has never
   met `%` cannot be asked their way to it. A refused line is written again, with the reason; after three refusals
   the friend's own version of the level's fixed question is said (below).
3. **No solution at level 1**: that prompt never holds it.
4. **Fixed answers chosen by code** (`learner_turn`): asking whether something is right gets `SAY_RIGHT`, or
   `SAY_FAILING`, which names the failing test, when one fails; asking for the code, the next line, the
   condition, the formula or the fix gets `SAY_CODE` when no test fails yet (every test passes, or nothing has run); while a test fails it makes the friend step in instead. A message saying they are stuck is never
   answered with a fixed line. No model is asked for a fixed answer.

The friend is also told the last three things it said and must ask about a different step.

**Fixed lines in each friend's voice** (`writing.VOICED`, `writing.FALLBACK`, `writing.voiced`). Every fixed line on
the code page has five versions, one per friend, with the same facts and placeholders in their own manner: the
question on Understand and its answers, the plan's outcomes (`PLAN_*`), the run results (`RAN_*`), the fallback
question of every level (`FIXED`, `PLAN_FIXED`) and the answers chosen by code (`SAY_CODE`, `SAY_RIGHT`,
`SAY_FAILING`). They are said when a model line fails the checks three times or there is no AI service, so the
friend keeps their voice either way. A friend without a version (or none chosen) says the plain line.
`scripts/leak_eval.py` measures this (README, "Your friend never gives away the code").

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
your code does. Now tell me why it works" (`session.CODE_FIXED`). Each Explain makes its own copy of the learner's
program as a lesson in the hidden set `mine-explained` (`<problem>-<attempt>.md`, then `-2`, `-3`, ...), so an
earlier explain session keeps its points. The copy's points are written for it by `prep.prep` (with line ranges
and inputs to try); without an AI service the problem's own points are used without them. Its rubric also holds
the problem's `tests` and `starter`, and `source`, the problem it came from. The ordinary session (sections 3 to
5) starts on it, with `code_attempt` set to the attempt. The page shows the code beside the friend: the lines of
the point being asked about light up, and so does the line holding the name the learner last typed or said.
The first time the friend asks about a point that has a `case`, it asks the case's question; the learner's next
message is the prediction, then the input runs on the program (`coderun`) and the result is kept in the
session's `cases` and shown beside the code (`line.try` while it waits, `line.run` once it ran).

**End page** (`codeEnd` in `ui/code.js`, from `App.code_attempt_for`). One sentence: the weakest part that is
not clear, with "Look again at line(s) N"; else the missed prediction; else that everything held. Then the code
with each point's lines coloured in the margin by status, the tests ("Decided by running your code"), the help
used, and every prediction beside the real value. The session's own summary follows, so each status is
backed by the learner's quote.

**Skill map** (`skills.py`, `coding.skill_map`). `skills_of` reads the reference solution's syntax tree:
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
`coding.due_practice` from the attempts: a practice problem is done when its latest attempt passes every test with
no answer shown. A problem where an answer was shown (`shown`) is **owed** until the learner has explained that
code (its explain session is finished) and done one of its practice problems: it is left out of `passed` (no ✓,
not skipped as solved on the path), `owes` lists what is left, and its card says "Counts after you explain it and
do one practice", "Counts after you explain it" or "Counts after one practice". Its first practice problem is
marked `required` and comes first.

**Results** (`coding.learned_later`, `App.results`). The Results page leads with the learner's own measure: of the
practice problems whose day has come (`due_practice` "came"), how many were solved on their own, days later
("Solved again later, on your own: 1 of 2", from the day 2 and day 7 ones) and right after (day 0), with each
one listed. Solving it again days later, with no answer shown, is the sign it was learned and not just done once.
The leak test follows under "Safety check: does the friend give the code away?".

Where they show: `/lessons` returns `practice` (`due`, `next`, `owed`, `owes`, `came`). A practice problem due today takes the
Problems page's one big message ("Practice · the same idea as Digit sum", or "Digit sum counts after this one"),
with Start, and "n more practice problems after it"; with none due, a quiet line names the next one and its day.
Practice problems are never listed with the others. The summary of an explain session ends with "One more like it,
on your own" and a Start button for that problem's practice problem due now (`code_attempt_for` adds `practice`
and `owed`). A practice problem goes through the same five steps.

## 1. Words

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
set named `mine` or `mine-<name>`), then its rubric, tests and starter. A program whose lines are not in the
lesson is not used. Both commands use the AI service saved on the Settings page, else `GEMINI_API_KEY`.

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
3. **Code writes the verdicts into the state** (`merge`). A verdict counts only if its quote is found in the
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
   - fails the leak check (one model call): it states or clearly implies an unexplained point, offers it as
     one of several options, confirms or denies a guess, or corrects a wrong claim. A case to think through
     is guidance, not a leak.

   A refused draft is written again with the reason, at most twice. After that, or when a line could not be
   written or checked, the friend says the move's fixed line. Every refusal is kept in the session; the page
   gets the reason, never the draft.
7. **Mood and motion**: the move sets the sprite and clip (section 7). When a point has just become clear
   and the move is `why`, `challenge` or `next`, the line starts with a short "got it" phrase.

A session ends on `wrap` or when the learner presses "I'm done".

## 3b. The friend's language, and asking from first principles (`session.py`, `signals.py`, `guard.py`, `brain.py`)

**The friend's language.** The Settings page keeps "Friend speaks": English (the default), 中文, or "Same as
me", which follows the language of the learner's last message. The lesson, its rubric and the page stay
English. A session not in English has `lang` (`zh` or `same`); an English session has no such key.

- Fixed lines: one Chinese set for all friends (`FIXED_ZH`, `GOT_IT_ZH`).
- The model's line and the first level of help: the same prompt with one paragraph added that asks for spoken
  Simplified Chinese and says the forbidden words are forbidden in translation too.
- The learner: `signals.py` reads "I'm done", giving up, asking for the answer and orders in Chinese as well,
  and tells the judge that the message is Chinese. A quote counts as found by its characters, so a verdict
  still needs the learner's own words.
- The guard on a Chinese line: at most 45 words, counting 1.6 characters as a word; "?" or "？"; a Chinese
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

There is no hint button: the friend steps in by itself (`session._needs_help`) when the learner says they are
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

- **Map** (`session.mastery`): `points`, one row per point with `id`, `name`, `status`, `hint` (the help level),
  `told`, `quote` (the learner's last words about it), `claim`, `section` (the section to re-read),
  `on_your_own` (clear at help level 0) and, in a code lesson, `lines`; then `counts` by status, `on_your_own`
  and `total`. Never the lesson's own sentence for the point.
- **Delivery** (`session.mastery`): for each point explained by voice, `fluent` or `hesitant` with the reason
  (below). Absent when no such point exists.
- **Cards** (`store.py`): one per point that is not `clear` at help level 0, replacing the point's old card.
  Front: the question the friend asked about it, or "Explain: <name>". Back: what the learner said last
  about it, never a model's words. Boxes at 1, 3, 7 and 14 days: "I knew it" moves a card up a box, "Not
  yet" back to the first.
  A point that is `clear` at help level 0 but `hesitant`, and has no card yet, gets one marked `hesitant`;
  the learner can decline it on the summary, which deletes it. No other card can be declined.
- **Recap** (`session.recap`): what the friend says after the last line, in the session's language: what the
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

### Hear it back (`ui/replay.js`, `delivery.turns`)

The summary lists the learner's turns as sentences. In a spoken turn every sentence is a button that plays the
learner's own recording.

- **Where the recording is.** The page keeps the recording of each hold of the talk button in its own memory,
  with the words and the word times the speech service returned for it, for the session in progress only (at
  most 60 holds). It is never written to disk, by the page or by the server, and it is sent nowhere new: the
  one place a recording goes is the speech service that writes down its words. Closing or reloading
  the tab drops it; the summary then shows the same sentences as text. A typed turn has no recording and no
  play control.
- **With word times** (`alignSentences`): the text of a hold is cut at `.`, `!`, `?` and `…`, and the words are
  dealt to the sentences in order, one word time per written word (by share when the two counts differ). A
  sentence plays from 0.12 s before its first word to the end of the turn, and the sentence being said is
  lit. The longest silence inside a sentence or right before it is its pause; when that reaches the bar of
  `delivery.own_usual` (2 s, or twice the learner's median pause) the sentence is underlined and carries the
  pause's length.
- **Without word times** (Gemini): the page knows which hold a sentence was said in and nothing finer. Any of
  its sentences plays that hold from its start, then the holds after it, and the turn's strip shows where the
  pauses were.
- **Edited words.** When the message that was sent is not the holds' text, the turn plays as a whole.
- **The turn's verdict.** `mastery.turns` (from `delivery.turns`) has, for every spoken turn, `{turn, verdict,
  reason, speaking_ms, pauses, long_pause_ms}`: the same verdict as above, here for the turn and not for a
  point. A hesitant turn has a dashed amber edge.

Playback decodes the recording with Web Audio, so it starts at the exact time in any format the browser
recorded.

## 6. Models and keys

The AI service is set on the Settings page (`aiservice.py`, `providers.py`, `secret_box.py`): one of the
three below, or "AI features off". "Check Connection & Save" saves the form and sends one small request; on
success the Model field offers the service's model list.

| Service | Address | Model | API key |
|---|---|---|---|
| Gemini | leave empty | `gemini-4-hydrogen` | a Gemini API key |
| Anthropic | `https://api.anthropic.com` | for example `claude-sonnet-5-5` | an Anthropic API key |
| OpenAI-compatible (local MLX / Ollama / OpenAI) | the server's address, for example `http://127.0.0.1:8089/v1` | the model's name on that server | leave empty for a local model |

- The System prompt prefix field (OpenAI-compatible only) is put before every system prompt.
- The key is stored encrypted (AES-GCM) in `.ducklet/ai.json`; the key that opens it is
  `.ducklet/secret.key` (mode 600). The page gets it back only masked.
- A saved key is bound to its service and to the address's host and port. An address must be `https://`
  unless it is on this computer or a private network.
- The model saved on the page judges, writes the line and checks it.
- With nothing saved on the page, `GEMINI_API_KEY` from the environment or `.env` is used, for Google's
  address only. `DUCKLET_MODEL`, `DUCKLET_FAST_MODEL` and `DUCKLET_CHECK_MODEL` then name the
  model for the judge, the line and the check (default `gemini-4-hydrogen`).
- Voice out and voice in use Gemini's speech models, so they need the Gemini service, unless the voice service
  is ElevenLabs (section 10).
- Every Gemini call goes through one transport with record and replay by request hash (`llm.py`). The other
  services are not recorded.
- Leak test: `gemini-3.8-flash` (`DUCKLET_AUDITOR_MODEL`) grades each line in `scripts/leak_eval.py`.
- No service: built-in rules (`MockBrain`) with fixed questions, so the app, the tests and CI run without a
  key.

## 7. Screens (`ui/`, plain HTML, CSS, JavaScript, no build step)

| Screen | What it holds |
|---|---|
| Pick a friend | Leo, Rin, Kai, Roxy and Mia side by side (two rows on a phone); a tap makes that friend wave and say one line in their own voice that shows how they think (Leo: "Hm. Let's try it on a tiny number first.") |
| Problems | The next problem of the path as the page's headline, with Start; "Start here": the path of `path.json`, numbered, with "✓ Tests pass" on those done; "More problems"; cards due today; then "Add your own code" and "Skill map" |
| Code | The steps strip (Write, Trace, Explain) in a header row, the status line, then three columns per step (below) |
| Add your own code | Name, what it should do, a working program |
| Skill map | One bar per skill: tests passed and predictions right |
| Summary | The end page of section 0, then "Recap", which shows the recap and says it; what needs another go first, then what was explained on your own; how the parts explained by voice came out; "Hear it back", the spoken turns as sentences that play the learner's own recording; the help given, each with its "Too much" flag; the cards made, with "No card for this one" on a card for a part explained hesitantly and, with a voice, a button on each card that reads its question out |
| Cards | One card at a time, flip, two buttons |
| Results | First "Solved again later, on your own" (`learned_later`) with each practice problem whose day came; then the leak test of `scripts/leak_eval.py`: both totals, the tries where the prompt alone gave the solution away, and every try |
| Settings | Friend and the language the friend speaks, voice on or off and the voice service, the AI service, sounds and listening reactions |

**One message per screen.** Each screen has one thing to see first, in the largest type on it: the next problem on
Problems, the status line on Write and Trace, the friend's line in Explain, the score on the end page. Everything
else is smaller and quieter, and no sentence is said twice. Every page is the same dark indigo hall, lit warm from
the upper left and from below, with few boxes: a slightly lighter surface only for the code, the boxes you type in,
the friend's line and the cards. The friend always stands in a lit card, because the sprites have a white ground
that is blended into the light behind them; on a phone the card is a round head-and-shoulders portrait. Only the
friend changes colour: their card's light, its glow and the edge of their speech bubble, picked from how they feel
(warm yellow for Mia, sage for Leo, lavender for Rin, sky blue for Kai, dusty rose for Roxy; `ui/friends.css`). The
hall, the layout and the sizes are the same for all five. The one action colour is the duck yellow.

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

**The five steps** (`ui/code.css`). Write, Trace and Explain are laid out in three columns:

| Step | Left | Middle | Right |
|---|---|---|---|
| Write | the problem, and the tests under it | the editor, with Run the tests and the puzzle | the friend and the help |
| Trace | the code with the line about to run lit, a test picker and the step buttons | the frames, the objects and the printed output | the friend and their reactions |
| Explain | the code, the lines being talked about lit | the conversation | the friend |

Understand and Plan have two columns, the friend and their line always on the right. **Understand**: "Work it out by
hand" on the left (the problem, the call `= ?` with a box for the value, a box for how they got it, Check, then the
result and "Next: say your plan"). **Plan**: on the left "How would you get there, step by step?" with the problem
folded away, the plan box (after acting out: their sentences numbered, the blamed words underlined in red, "Change
the plan"), then the theatre and the help cards (the worked example, a plan said plainly); "Tell <friend> where
you're stuck" under the friend.

On a narrower window the columns fold into two, and on a phone into one.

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

**The friends** (`config.py`, `session.py`, `writing.py`): five classmates with the same rules and a different manner.
Each is written as fields, the way character tools split a character: who they are, how they talk (sentence length,
exclamation marks, pet words), what they notice first, where their pictures come from, a flaw, how they react when
lost and when it clicks, what they never say, and four sample lines. `config.persona()` joins the fields into the
paragraph every prompt gets, with the rule that pictures and pet words vary and never repeat two lines running. Each
friend also has fourteen fixed lines and four "got it" openers for Explain, their own version of the fixed lines on
the code page (`writing.VOICED`: the question on Understand, the answers to it, the plan that works, all tests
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

**Sounds** (`ui/sounds.js`). The page plays its sounds with Web Audio. Each one comes from its file in
`ui/assets/sounds/` when the file is there and decodes; otherwise the page makes it itself, as below.

| Sound | When | File | Made by the page |
|---|---|---|---|
| chime | a point becomes clear | `chime.mp3` | two sine notes (880 and 1320 Hz) that ring out in half a second |
| end phrase | the session is over | `end.mp3` | three rising notes (C, E, G), about 1.2 s |
| room tone | while the session is open, in the mode "Cues + room" | `room.mp3`, on a loop | looped white noise through two low-pass filters (420 and 900 Hz) |

- **The files** are made with ElevenLabs Sound Effects by `scripts/make_sounds.py` from short prompts kept in
  the script: a soft two-note marimba chime of 0.8 s, a gentle three-note rising phrase of 1.8 s, and 20 s of
  quiet study-room ambience asked for as a seamless loop (model `eleven_text_to_sound_v3`, MP3 at 44.1 kHz).
  The script also writes `sounds.json`, the list of the files that are there; the page asks only for the files
  on that list, so a missing file costs no request. After the first press the page fetches the list and the
  files once, decodes them with its one audio context and keeps them. A file that is missing, does not decode
  or holds only silence is left out and the page's own sound plays in its place; so does a cue asked for
  before its file has decoded. A room tone that began from noise switches to its file when the file arrives.
  The silence an MP3 file carries at its start and end is cut off, so a cue starts at once and the room loop
  has no gap.

- **The setting** is "Sounds: Off / Cues / Cues + room" on the Settings screen, "Cues" at first. The browser
  keeps it (`localStorage`, `ducklet.sounds`). Pressing a choice plays the chime.
- **Nothing before a press.** The audio context is made for the first sound after the learner has pressed
  or typed; before that every cue does nothing. All of these sounds share that one context.
- **The friend's voice comes first.** `friend.js` tells `sounds.js` when a voice starts and ends. While one
  plays, a chime is skipped, a cue that is ringing fades out, the room tone drops to a quarter, and an end
  phrase waits for the end of the line. At the end of a session the phrase comes after the spoken recap.
  On the summary one sound plays at a time: a recording played back stops the friend's voice, and the recap
  or a card read out stops the recording. Two cues never ring over each other; the end phrase takes the place
  of a chime that comes with it.
- **Levels**: a note peaks at 0.05 of full scale; the room tone is noise at 0.05 before the filters, which
  leave a low hum. A file is played as loud as the sound it stands for: a cue file is scaled so its loudest
  sample matches the peak the page's notes reach together (0.068 for the chime, 0.058 for the end phrase), and
  the room file so its RMS matches that of the filtered noise (0.105 per unit of the room level, so about
  0.005 at 0.05). The room level, its drop under the voice and every rule above are the same for files. The room tone stops when the tab is hidden, when the session is over and when the screen
  is left.

**Listening reactions** (`ui/reactions.js`). While the learner holds the talk button, the friend reacts to a
pause: the `listen` clip (a blink and a tilt of the head), the mark beside them, and, with a voice service, a
tiny sound.

- **The moment** comes from the loudness readings `delivery.js` already takes, 20 a second. `hearLevel(state,
  level, ms)` takes one reading and says whether to react now; `reactionTimes(levels, frameMs)` runs it over
  a whole row and is a pure function. The friend reacts when the learner has spoken for 1.2 s since the last
  pause and has then been silent for 550 ms, at most once in 6 s and once per pause, and not once a silence
  has lasted 1.5 s. Silence is anything under 15% of the loud level so far; a sound shorter than 100 ms is a click.
- **Never over the friend.** No reaction while either friend's voice plays.
- **The sound**: on the first hold the page asks `/speak` for "Mm.", "Mm-hm." and "Oh?" in the friend's
  voice, once per friend, and keeps the three clips in memory; a reaction plays one of them at 0.3 of full
  volume. Without a voice service, or with the voice turned off, the reaction is the clip and the mark only.
- **The setting** is "Listening reactions" on the Settings screen, on at first, kept by the browser
  (`ducklet.reactions`).

**The speaking mark** (`ui/reactions.js`, `voiceMark`). Four small bars beside the friend's face are shown
while the friend's voice plays. `friend.js` reads the loudness of the playing audio through an analyser on
every frame and hands it to the mark, which sets the height of its bars from it; a listening reaction shows
the same mark for a moment with one rise of the bars. The mark is a sibling of the friend's box and never a
parent of it: a parent with a transform, an animation, a filter or an opacity is a layer of its own, and the
friend's white ground would show in it as a white box. With reduced motion the mark is shown still and a
reaction plays no clip.

## 8. Server and API (`web.py`, `app.py`)

The server uses the standard library only and listens on loopback. It checks the Host header, requires a
page token on every POST, sends a strict Content-Security-Policy, and serves static files with byte ranges.
The page puts every lesson or learner value on screen as text. JSON in and out, under `/api/v1`:

| Method and path | Does |
|---|---|
| GET `/lessons` | the problems with progress and due counts, `path`, `passed` (problems that count as solved), `skills` and `practice` (the practice problems due, the next one, and the problems owed one); the saved friend and voice setting |
| POST `/code` `{lesson, friend, fresh?}` | goes on with the latest attempt at a problem, or starts one (section 0); returns it |
| GET `/code/{cid}` | the attempt as the page shows it |
| POST `/code/{cid}/run` `{code}` | runs every test; `{results, rewards, said}` |
| POST `/code/{cid}/help` `{code, message?, idle?}` | the answer to a typed message, or the friend stepping in (one support level more) when the message says the learner is stuck, asks for the code again, or `idle` is true with tests failing; the puzzle comes once at level 3. `{text, step, why, puzzle?, results}` |
| POST `/code/{cid}/puzzle` `{order}` | which puzzle lines are in place: `{right, done}` |
| POST `/code/{cid}/match` | each plan sentence's lines in the code: `{sentences, lines}` (`lines` is null without an AI service) |
| POST `/code/{cid}/probe` `{said}` | marks the guess for "Guess, then see": `{mark, real, plan, said}`; 409 when nothing is asked |
| POST `/code/{cid}/trace` `{test}` | the trace of one test with its stops; 409 until every test passes |
| POST `/code/{cid}/predict` `{stop, said}` | marks one prediction: `{answer, mark, said}` |
| POST `/code/{cid}/explain` `{friend?}` | makes the explained lesson and starts its session: `{session}`; 409 until every test passes |
| POST `/code/add` `{title, problem, code}` | adds a problem of the learner's own; needs an AI service |
| POST `/sessions` `{lesson, friend, review?}` | starts a session; returns it with the hello line. The friend's language is the saved `speak` setting. A problem with tests is refused with 409: only its `mine-explained` copy can be explained |
| POST `/sessions/{id}/say` `{text, two_step?, spoken?}` | one turn; with `two_step` only the judgement (the map changes, `pending` is true); `spoken` is the turn timings of a turn said out loud (section 5) |
| POST `/sessions/{id}/reply` | the second half of a two-step turn: the friend's line |
| POST `/sessions/{id}/finish` | ends it; returns the map and the cards |
| POST `/sessions/{id}/flag` `{index}` | flags the friend's line at that place in the log as "Too much", or takes the flag away; returns `{flagged}`. Any other place is refused with 400 (section 4) |
| GET `/sessions/{id}` | the session as the page shows it |
| GET `/cards?due=1` · POST `/cards/grade` `{id, knew}` | review cards |
| POST `/cards/decline` `{id}` | deletes a card marked `hesitant` |
| GET, POST `/settings` · POST `/settings/check` | friend, voice, `speak` (`en`, `zh` or `same`), the AI service fields, `partners` (section 10); the connection check |
| POST `/settings/check/elevenlabs` | one small request with the saved key: `{ok, note}` or `{ok, error}` |
| POST `/speak` `{text, friend, mood?}` | audio (WAV), cached by hash; needs a voice service |
| POST `/speak/stream` `{text, friend, mood?}` | `{url}`: where to play the line while ElevenLabs is still making it, or `{url: null}` when the voice is not ElevenLabs (`voicestream.py`) |
| GET `/voice/{ticket}` | the line as MP3, each piece sent as it comes; a byte range is served once the clip is whole. A ticket lives ten minutes and needs no page token; the finished line is kept in `audio/<hash>.mp3` |
| POST `/transcribe?session=` (audio body) | `{text, words}`; needs a voice service. `words` is null through Gemini |
| GET `/results` | `learning` (`later`, `right_after`, `rows`) from the learner's practice problems, and the leak test report, `results/leak-report.json` |

A session as the page gets it:

```json
{"id": "s-…", "lesson": {"id": "…", "title": "…"}, "friend": "mia", "review": false,
 "turn": 3, "max_turns": 12, "done": false, "pending": false,
 "line": {"text": "Wait, why …?", "move": "why", "mood": "curious", "clip": "ask"},
 "held": [{"turn": 3, "reason": "It would have given away a point you have not explained."}], "held_total": 1,
 "focus": "p2", "hint": {"level": 2, "point": "p2", "kind": "section", "heading": "…", "text": "…"},
 "help": {"point": "p2", "level": 2},
 "map": [{"id": "p1", "status": "clear", "name": "Dividing by the count", "label": "", "hint": 0, "quote": "…"},
         {"id": "p2", "status": "vague", "name": null, "label": "it divides by something…", "hint": 2, "quote": "…"}],
 "log": [{"who": "you", "text": "…", "turn": 1, "level": null}]}
```

`held` lists the drafts refused in this turn, `hint` is what the friend holds up when they last stepped in, and
`help` is the point more help would be about, with the level already used on it. A point's `name` is null until
the point is clear or the session is over. A session about the learner's program also has `code` (`{lang,
lines}`), `lines` on each map row, and on the line `try` or `run` (section 0, Explain). `flagged` (absent on a
session that has just started) lists the places in the log of the lines flagged as "Too much". A finished
session also has `mastery` (section 5), `cards` and `recap`, the recap as text. `mastery.delivery`
lists `{id, name, verdict, reason, turn, speaking_ms, pauses}` for the points explained by voice; the summary draws
each of those turns as a strip, speech as solid stretches and pauses as gaps, in proportion. `mastery.turns`
lists every spoken turn (section 5, "Hear it back").

## 8a. Trace (`trace.py`)

Off by default. With `DUCKLET_TRACE=1` in the environment or in `.env`, the server appends one JSON line to
`traces/<session id>.jsonl` after every turn, and one when the session ends. The hello
line and the first half of a two-step turn write nothing.

A step's line:

```json
{"time": "2026-01-05T10:02:11Z", "session": "s-…", "lesson": "mine-code/average", "friend": "mia",
 "step": "turn", "turn": 3, "learner": "it divides by something so the numbers stay small",
 "decided": {"about": [{"id": "p2", "verdict": "partial"}], "signals": [], "move": "why", "focus": "p2",
             "statuses": {"p1": "clear", "p2": "vague"}},
 "checks": [{"by": "friend", "draft": "…", "ran": ["shape", "terms", "leak"], "verdict": "refused",
             "kind": "leak", "reason": "…", "detail": "…"},
            {"by": "friend", "draft": "Wait, why …?", "ran": ["shape", "terms", "leak"], "verdict": "passed"}],
 "line": "Wait, why …?", "tokens": {"calls": 4, "input": 5210, "output": 318},
 "log_entries": 7, "held_total": 1}
```

- `step` is `turn`. A turn in which the friend stepped in has `decided.move` "help" and `decided.help_level`.
- `checks` has one entry per draft, in order. `ran` names the guard's checks the draft went through: `shape`
  (not empty, short, a question, no grading), `terms` and `leak`. The guard stops at the first check that refuses. `verdict` is `passed`, `refused` (with `kind`,
  `reason` and `detail`), `error` (a model call failed; `detail` is the error's type) or `fixed line` (one of
  the friend's fixed lines, which are not checked).
- `tokens` counts the model calls of the step, both halves of a two-step turn together.
- `log_entries` and `held_total` say how far the session's log and its refused drafts had come, so the next
  line starts after them.
- The closing line has `step` `end` with `turns`, `points`, `clear`, `on_your_own`, `refused` and the
  session's `tokens`.

What is never written: API keys, recordings, and the timings of a spoken turn. Every
text passes through `llm.redact` with every key the app holds (the AI service's, the environment's Gemini key,
ElevenLabs'), so a key that a model or a learner repeats comes out as `***`.

`python -m ducklet trace` lists the traced sessions; `python -m ducklet trace <session id>` prints one,
step by step.

## 9. Files kept on disk (`.ducklet/`, ignored by git)

`code/<attempt id>.json` (section 0), `sessions/<id>.json` (with the timing numbers of spoken turns; never audio), `cards.json`, `settings.json` (friend, voice, the friend's language), `ai.json` and `secret.key` (the AI
service), `audio/<hash>.wav` and `audio/<hash>.mp3` (spoken lines, the streamed ElevenLabs lines, and the clips of the review audio), `partners.json` (the optional service), `elevenlabs_voices.json` and
`voice-previews/` (the designed voices), `narrator_voice.json` (the learner's cloned voice, from
`review-audio --sample`), `review-<date>.mp3` (section 10), `feedback.jsonl` (the lines
flagged as "Too much", section 4), and with `DUCKLET_TRACE=1` `traces/<session id>.jsonl` (section 8a).
The learner's recordings are not here or anywhere on disk: they stay in the browser tab's memory (section 5).
A folder made under the app's first name, `.studyfriend/`, is still used when there is no `.ducklet/`, and
`STUDYFRIEND_*` settings still work where no `DUCKLET_*` one is set.

## 10. Optional services

One service can be added. It is not needed: with no key the app and its tests behave as described above and
never contact it. Its key is saved encrypted in `partners.json` (`partners.py`) and shown back masked, like the
AI service's. The service has one fixed address in the code, so its key cannot be sent anywhere else; a key in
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
  ElevenLabs (`partners.json` `denoise`). When it is ticked, each recording first goes to the Voice Isolator,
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
