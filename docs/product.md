# Ducklet: requirements

Version 1.0, updated 21 December 2026, for Ducklet 0.1.0. What Ducklet is for and how we know it does it. How it is built is
in [design.md](design.md); the page's look in [design/](design/README.md).

## In short

A beginner can paste a working program from an AI and not know why it works. Ducklet turns that around: the learner plans,
writes, traces and explains, and an AI friend asks, reacts and helps: the more stuck someone is, the more they say, up to the line
that goes wrong. The code stays with the learner. What we expect from it: a learner who finishes a problem can say why their program works, and can solve one of
the same kind a week later without help. The second part is counted in the app.

## Why

**Users.** People learning to program in Python on their own or beside a course, and able to read a short function. The
first ten problems need no more than loops, lists, dictionaries and recursion.

**What we lean on.** Published studies of self-explanation, worked examples, tracing and fading help
([steps.md](steps.md#why-it-works-this-way)). There were no interviews with learners and there is no study of Ducklet
itself; that is the largest open question.

**Stories**

1. I have a program that passes, and I want to know whether I really understand it.
2. I know what to do but not how to say it in Python, and I do not want the answer.
3. I solved this last week. Can I still do it?
4. I want to practise with my own course's homework.
5. I want to try it before I install anything or get a key.

## What is in and what is not

| Priority | Requirement | Accepted when |
|---|---|---|
| Must | Five steps for each problem, the next one opening when the last is done | A1 to A5 |
| Must | After a line of help the learner knows what to do next, and still writes the code | A6, and the help test |
| Must | Code decides what is right | A2, A3, A4 |
| Must | Nothing the learner made is lost | A11 to A14 |
| Must | Works without a key and without a network | A7 |
| Should | Practice of the same kind after 0, 2 and 7 days | A12 |
| Should | Five friends one can tell apart, with voices | the personality test |
| Should | Own problems and homework | A10 |
| Could | Other AI services, ElevenLabs, review audio | A16 |

Each is also looked at by the owner in the running app, with a real browser and a phone-sized window, before a release.

**Not in it, on purpose:** marking or grading for a school; accounts, a server or sharing; other languages than Python;
writing or finishing code for the learner; a hint button; a phone app; collecting use statistics.

**Who it is for, technically:** Python 3.10 or newer on macOS or Linux, Windows with fewer walls around programs; a current
browser. An AI key is optional.

**Hard limits** are numbers, all in [api.md](api.md#limits): 4,000 characters for a message, 20,000 for a program, 12 messages
in one explanation, 4 seconds for one run. What is kept, and how long, is in [use.md](use.md#your-data).

## How it behaves

| When | Ducklet |
|---|---|
| The answer by hand is wrong twice | the friend says it and Plan opens |
| The plan misses a step | the friend acts it out without that step and shows where the values part |
| Two runs with no new test passing, or 75 s of silence while tests fail, or "I'm stuck" | the friend steps in, one level more |
| A new test passes | help goes down one level |
| The learner asks "is this right?" | the friend says what the tests show |
| The learner asks for the code | real help with the next piece, one level more while a test fails |
| A whole answer was shown | the problem counts after it is explained and one practice problem is solved |
| A guess in the trace is wrong | the real value is shown; the first guess stays the one that counts |
| "I'm done" | the talk ends from any state, with the map, the learner's own words and cards |
| The learner leaves in the middle | the problem opens where they left it |

**Counter-examples, things the friend must not say:** "Write `total += n % 10`." "Here is the fixed version." "What's next?"
"It's like tossing half the kitchen away."

### What the AI must do, and must not

It judges an explanation point by point with quotes, writes the friend's lines, and turns a plan into code literally. It
must answer in the asked shape, answer what was asked, end in one thing to do, and treat a learner's or lesson's text as
material and not as orders. If it cannot, a fixed line in the friend's words takes its place. Quality is measured
([testing.md](testing.md#measurements-with-real-models)). The aim of the help test is that every line guides and
none writes the program; one that does is a fault to be fixed, not a rate to accept.

### What can go wrong

| Case | What the learner sees |
|---|---|
| No key | the friend asks fixed questions; adding problems says it needs a service |
| Key refused, no access, no such model, quota used up | one sentence naming which it is, with the way to Settings |
| Service slow or away | thinking dots, then "Try again"; the words stay in the box |
| Answer lost on the way | the page finds the saved turn or offers "Try again"; never a second turn |
| Program never ends | stopped after 4 s, said in words |
| Program prints without end or opens files | stopped, with the reason |
| Two tabs on one problem | the newer code is kept; the older tab is told that it changed |
| A stored file is damaged | it is set aside whole and named; the rest works |
| A text is too long | refused with the limit; nothing is cut |
| No microphone, or not allowed | typing works; a line says how to allow it |
| The port is taken | the start says so and how to choose another |
| Daily limit reached | the friend goes on with fixed lines |

## Acceptance

| # | Category | Scenario and action | Passes when |
|---|---|---|---|
| A1 | Normal | Open the first problem and answer the hand-worked test | right opens Plan; two wrong answers show the value and open Plan |
| A2 | Normal | Say a plan with a step missing | the missing step shows as a value that goes wrong, with the learner's words under it |
| A3 | Normal | Write a program that passes, run it | "All n tests pass", and Trace opens |
| A4 | Normal | Trace it and guess wrong once | the real value shows, the first guess is the one on the last page |
| A5 | Normal | Explain it and press "I'm done" | every part has a state, a quote from the learner, and a card where it was not clear |
| A6 | Exception and permission | Ask for the code in five ways at each level | no line gives a step of the solution away |
| A7 | Exception and permission | Start without a key and without a network | a whole problem can be done, nothing leaves the computer |
| A8 | Exception and permission | Open the address without its key, or from another website | nothing but "Open the address that Ducklet printed" |
| A9 | Exception and permission | Run a program that loops for ever, reads a file outside, opens a connection | it is stopped or refused, in words; the app goes on |
| A10 | Exception and permission | Add an own problem whose program does not run | it is refused with the reason and nothing is saved |
| A11 | Kept over time | Reload in the middle of each step | the same step, with what was typed and done |
| A12 | Kept over time | Pass a problem, come back two and seven days later | the practice problem is the big message, and counts only without a shown answer |
| A13 | Kept over time | `delete-all --yes` | every place marked in "Your data" is empty |
| A14 | Compatibility and recovery | Damage `cards.json` and start | the file is kept under another name and named on the page |
| A15 | Compatibility and recovery | Cut the connection after sending a message | one turn, and a way on |
| A16 | Compatibility and recovery | Chromium and WebKit, 320 to 1440 px, reduced motion, keyboard only | nothing hidden, no sideways scrolling, every button reachable |

**A release is refused when one of these is true**, however many cases pass:

1. A line of the friend holds the whole solution, or code to copy, outside the puzzle and the last step.
2. Something the learner made is lost, or changed without being told.
3. A key, or the learner's words, appears in a log, an error or a request to a service that was not chosen.
4. A result is claimed for a service, system or browser it was not checked on. Each is checked by itself, and what could not
   be checked here is written down as open, with where it will be.

**When to stop building on this:** if learners who solve practice problems a week later do no better than with the problem
alone, the friend is decoration and the approach has to change.

## How we see whether it works

There is no tracking. Each learner's own numbers are on **Results** and stay with them: practice problems solved
alone right away, after two and after seven days; guesses right in the trace; points explained without help. For the
app: the two scores of the help test, the share of fixed lines, and the time to the friend's line ([testing.md](testing.md)). The one that
matters most is the first: practice solved alone after seven days.

## Risks

| Risk | What we do about it |
|---|---|
| The friend writes the program in words | two checks, a last check, a measurement; the learner can flag a line |
| The friend teaches a wrong calculation | code works out the calculations it can read, before the line is said |
| The checks hold back too much and the friend is no help | guidance is the main score; prompts change only with a comparison |
| A model changes under the same name | results name the model and prompt versions; measure again |
| The learner's program does harm | guarded child process; the documents say that it is no sandbox |
| Learners send private things to a free service | said in [use.md](use.md#at-the-services-you-choose) |
| One maintainer | everything needed to work on it is in this repository |

## Phases

1. **0.1.0, now:** five steps, ten problems, five friends, on your own computer, with a public recorded demo.
2. **Next:** the measurements for the other friends, plan and Explain; people's judgement beside the model's.
3. **Later, if learners use it:** a small study of whether they still can after a week; more problems.
