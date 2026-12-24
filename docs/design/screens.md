# Screens

Each screen has one thing to see first. It loads its own code when it is opened, and its look is in its own sheet.
`sheets.js` lists the sheets each screen loads, so the first one, Pick a friend, stays under 80 KB on a phone.

| Screen | First thing you see | Code | Sheet |
|---|---|---|---|
| Pick a friend | "Who do you want to study with?" and the five friends | `pick.js` | `pick.css` |
| Problems | the next problem, with Start | `home.js` | `home.css` |
| Understand | the call to work out, with a box for the answer | `code-understand.js` | `understand.css` |
| Plan | the question "How would you get there, step by step?", then the plan being acted out | `code-plan.js`, `code-stage.js` | `plan.css` |
| Write | the status line: "Make both tests pass" | `code-write.js`, `editor.js` | `write.css` |
| Trace | the status line: the question of this stop | `code-trace.js`, `trace.js` | `trace.css` |
| Explain | the friend's line | `session.js`, `session-*.js` | `session.css` |
| The end of a problem | "3 of 5 explained on your own" | `summary.js`, `summary-parts.js` | `summary.css` |
| Cards | the question of the card | `cards.js` | `cards.css` |
| Results | what was solved again later | `results.js` | `results.css` |
| Settings | the friend | `settings.js`, `settings-*.js` | `settings.css` |
| Add your own code | the headline | `add.js` | `settings.css` |
| Skill map | the headline | `skills.js` | `results.css` |

`code.css` holds what the code steps share: the strip of steps, the status line, the code with its line numbers.
`demo.css` is only for the recorded demo: a line at the foot of the page, outside the app, and a ring on the next
button. `demo-intro.js` and `demo-intro.css` are its first screen, which the app does not have. Every word on the page is in
`strings.js`, `strings-code.js`, `strings-session.js` or `strings-more.js`.

## Widths

| Width | Layout |
|---|---|
| over 1100 px | up to three columns: material, work, friend |
| 821 to 1100 px | two columns; the material moves on top |
| up to 820 px | one column; the friend is a round portrait beside their line; headings one step smaller |

No page scrolls sideways at any width from 320 px. Code and tables scroll inside their own box. At the bottom of a
phone, the box to type in stays at least 24 px clear of the edge, plus the safe area of the phone. In Write, in
Explain and in Plan once the friend has acted, the box and Send stay at the foot of a phone's window, and a new line of the
friend scrolls into sight above them. In Plan it stands under the plan it is about, and stays there while the plan is changed.
In Understand it moves under the card once the answer is worked out, next to the way on.

On a computer the friend's column ends with the window. A long line takes its room from the friend's picture, which then
shows them from the shoulders up, and in Explain an open card of help scrolls inside itself. So from 1280 x 720 up the box
and Send are in sight without scrolling, whatever the friend says.

What a finger needs (44 px) follows the kind of pointer, not the width. The size of type never does.

## Between screens

An answer that arrives after the learner went to another step or screen is kept, never drawn there. What is typed
meanwhile stays.

A screen that takes a moment shows the thinking dots with a label. A link of the bar fetches its screen when the
pointer or the focus reaches it. A failed screen says so in one line, with "Try again".

## States every screen needs

First visit, nothing there yet, usual, a lot (long names, eight points), failed, and reduced motion.
