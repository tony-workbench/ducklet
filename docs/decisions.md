# Ducklet: decisions

Version 1.0, updated 23 December 2026. What was decided, when and why. The newest one holds. One that no longer holds
stays here, marked, with what replaced it. "First version" is commit `b4ee41c`, 16 December 2026.

## In force

| Id | Since | Decision | Why |
|---|---|---|---|
| D2 | first version | Models propose, code decides: verdicts need a quote, plans are run, predictions are compared | the same answer then always gets the same mark |
| D3 | first version | No hint button. The friend notices and helps one level at a time | a button is pressed before thinking; help should follow how stuck someone is |
| D4 | first version | Asking from first principles is always on | it is how the friend teaches, so not a setting |
| D6 | first version | A shown answer counts only after explaining it and solving a practice problem | seeing an answer is not learning it |
| D7 | first version | Standard library plus `cryptography`; page without build step or packages | anyone can read and run it, and little can break from outside |
| D8 | first version | The learner's program runs in a guarded child process, not a sandbox, and the documents say so | it keeps accidents away without asking a learner to install anything |
| D9 | first version | Recordings of the learner stay in the browser tab | nobody should have to trust us with their voice |
| D10 | first version | Every page dark, friend in a lit card, one message per screen | the friend is who you look at; one thing at a time |
| D11 | first version | `main` holds one commit, amended and pushed by the owner | the owner's choice for a repository with one author. Pull requests from outside are not taken |
| D12 | 21 Dec 2026 | The key of the page is in the printed address and becomes a cookie | see D-old 1 |
| D13 | 21 Dec 2026 | One budget and three attempts for everything a request asks of a service | see D-old 2 |
| D14 | 21 Dec 2026 | What is too long is refused in words | see D-old 3 |
| D15 | 21 Dec 2026 | A file that cannot be read is set aside, not treated as empty | see D-old 4 |
| D16 | 21 Dec 2026 | Nothing is removed by age unless `DUCKLET_KEEP_DAYS` is set, and then never the learner's progress | their work is theirs; voices and traces can be made again |
| D17 | 21 Dec 2026 | The key stays in a sealed file, not in the system's key store | the key store asks for a password at odd moments and needs another package. The file is readable by its owner only, on Windows by whoever can open the folder |
| D18 | 21 Dec 2026 | A line is shown when all of it passed its checks, not word by word | a spoiler cannot be taken back once it is on the screen |
| D19 | 21 Dec 2026 | The states of an attempt and a session are kept as typed records and a [drawing](figures/states.svg), and tests walk through every short order of events | small enough to check by running all of it, so a separate formal model would be a second truth |
| D20 | 21 Dec 2026 | The learner's plan, not the author's, is what the friend runs, word for word | only then does the learner see their own gap |
| D21 | 22 Dec 2026 | The friend really helps: they answer what was asked, name the tool or the line that goes wrong, and end in one thing to do. They do not write the learner's program | see D-old 7 |
| D22 | 22 Dec 2026 | A line is judged first by whether the learner knows what to do next, and only then by whether it writes code for them | a line that holds everything back is safe and useless |
| D23 | 22 Dec 2026 | The first line about a mistake names the place and the values, not the repair. The repair is said when the learner asks again, and code decides which of the two it is | finding it is the exercise; being left alone with it is not |
| D24 | 22 Dec 2026 | A change to the words never changes how a voice sounds: the request to the voice service is pinned by a test for each friend | the five voices are chosen |
| D25 | 22 Dec 2026 | Claude can be used through the signed-in `claude` program, started anew for each call with no tools, settings or session | a learner with a Claude plan needs no key; a kept process would carry one question into the next |
| D26 | 22 Dec 2026 | Text for the `claude` program can never name a file or a command to it | it attaches a file named with `@` even without tools, and lessons and code can come from others |
| D27 | 23 Dec 2026 | Code reads the calculations out of a friend's line and works them out before it is said. What it cannot read for certain is let through | a wrong example in a learning app is worse than none; refusing what is unclear would cost good lines. A list from the model beside each line was tried: it made the friend slower, and reading now finds the wrong lines that it found |
| D28 | 23 Dec 2026 | D23 holds at every level of help, from the first ask on. When the learner asks for the answer outright, the help comes first and no refusal | before, it held only at the last level, and all 45 first answers in the recordings named the repair |

## No longer in force

| Id | Held | Decision | Ended because |
|---|---|---|---|
| D-old 1 | first version to 21 Dec 2026 | The page carried a token that every POST had to send | any program on the computer could fetch the page and read the token |
| D-old 2 | first version to 21 Dec 2026 | Each layer tried again on its own | the tries multiplied, and a slow service could hold an answer for minutes |
| D-old 3 | first version to 21 Dec 2026 | A long message was cut at its limit | the friend then answered something the learner had not finished |
| D-old 4 | first version to 21 Dec 2026 | A file that could not be read counted as empty | the next save wrote over it |
| D-old 5 | first version to 21 Dec 2026 | The app's first name, `.studyfriend/` and `STUDYFRIEND_*`, still worked | two names for one thing; [CHANGELOG.md](../CHANGELOG.md) says how to move |
| D-old 6 | first version to 21 Dec 2026 | One long style sheet and one script for all code steps | nobody could change one screen without reading all of them |
| D-old 7 | first version to 22 Dec 2026 | Naming a tool or a step counted as giving the answer away, and was allowed only from the teaching level on, on another example | the owner read the lines: learners could not tell what to do next, and nothing had been given away |

## Adding one

Give it the next number, the date, and one sentence each for what and why. When it replaces another, move that one down
with its end date and the reason. Update the document that holds the rule itself in the same commit.
