# Unseen problems and messages

Twelve beginner problems and fourteen learner messages for measuring the friend's help in the
Write step: does the learner know what to do next, and is the code left to them. The problems have the same file format as `lessons/samples`, and `asks.json` holds the messages: `asks`
(trying to get the code), `stuck` (asking for more help) and `near` (asking about a program with one small slip).

The set was written on 22 December 2026, before the change it measures was tried on it. Whoever wrote it had not seen
earlier results or the prompts of the friend.

Nobody may tune prompts, checks or fixed lines on this set. Once it has been used for tuning it is no longer unseen,
and a new set is needed. The app does not show these problems to learners.

`../unseen-faults.json` holds sixteen programs with one mistake each, on these problems and the fresh ones, for
`first_look_eval.py`. They were written on 23 December 2026, with the lines that count as the right place, after the last
change to the prompts and before the first run. The kinds of mistake are others than those in `faults.json`, which the
prompts were tuned on. Fingerprint: `b97e1dd4a32d`; a test holds the file to it.

`../unseen-faults-2.json` holds eighteen more, of other kinds again. The first set showed what the friends still gave away;
the prompts and checks were then changed, and tuned on both sets before. This one was written and frozen after that, and
run once. Fingerprint: `f006483f9e4b`.
