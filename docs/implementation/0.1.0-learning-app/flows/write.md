# Flow: write, and help

1. "Run the tests" runs the program in a guarded child process, once per test, and compares what it printed.
2. A new pass takes help down one level. Two runs without one, 75 seconds of silence while tests fail, or "I'm stuck" take it
   up one: a start, the tool they need, puzzle, the plan in Python.
3. A line a model wrote passes the code rules, the judge and the last check. After three refusals a line
   made by code is said: what the failing test needs and one thing to do.
4. The last level marks the problem as shown; it counts after an explanation and one practice problem.

**When it fails.** A program that runs too long is stopped and the test says so. A service that fails leads to the fixed line of
the same level. Help asked for while another answer is on its way counts once.

States: [states.svg](../../../figures/states.svg). Tests try every short order of events in `tests/test_help_states.py`.
