# Ducklet: known faults

Version 1.0, updated 23 December 2026. Search here by symptom, screen or system before you look into a fault. If it is
here, go on from its evidence, and check whether its status still holds. How a bug is worked on:
[CONTRIBUTING.md](../CONTRIBUTING.md#bugs).

## How to enter one

Enter it before you fix it. The id is `DUCK-YYYY-MM-DD-NNN`, the last part counting within the day. The title names what goes
wrong, not the fix. Only these statuses:

| Status | Means |
|---|---|
| observed | it was seen again, the cause is not proven |
| open | the cause is proven, nothing keeps it from coming back |
| mitigated | something protects against it, not all of it is confirmed |
| guarded | the protection, a test that fails without it, and a look at it on a real system are all there |
| superseded | a later entry or another design replaced it; name it |

```text
### DUCK-YYYY-MM-DD-NNN: <what goes wrong>
- Status:
- Surface:
- Platforms:
- Symptom:
- Trigger:
- Root cause:
- Violated invariant:
- Evidence:
- Required protection:
- Failure recovery:
- Regression coverage:
- Real-device verification:
- Guide update:
```

## Entries

### DUCK-2026-12-21-001: An unreadable cards file is read as empty and then overwritten

- Status: guarded
- Surface: Cards, and every other file in the state folder
- Platforms: all systems
- Symptom: all review cards are gone after one damaged file
- Trigger: `cards.json` holds broken JSON or cannot be opened, then a session ends
- Root cause: the reader gave back the default for a missing file and for any error alike, and the next save wrote the
  new cards over the old file
- Violated invariant: what the learner made is never lost without a word
- Evidence: the reader of commit `b4ee41c` caught every read error in `store.py`
- Required protection: only a missing file is empty; a damaged one is renamed and kept, one of a newer format is refused
- Failure recovery: the page names `cards.json.damaged-<time>`; repair it and put it back while the app is stopped
- Regression coverage: `tests/test_storage.py`: `test_a_damaged_file_is_set_aside_and_reported`,
  `test_a_damaged_card_file_is_never_overwritten`
- Real-device verification: tests on real files on macOS; Linux and Windows in CI
- Guide update: [design.md, section 9](design.md#9-files-kept-on-disk-filespy-storepy-housekeepingpy)

### DUCK-2026-12-21-002: A turn whose answer was lost cannot be sent again

- Status: guarded
- Surface: Explain
- Platforms: all browsers
- Symptom: the page says the message failed, but it counted; sending it again is a second turn or an error
- Trigger: the connection drops after the server saved the turn and before the page has the answer
- Root cause: a message had no name of its own, so the server could not tell a repeat from a new one
- Violated invariant: one message is one turn
- Evidence: an answer dropped on purpose in the test below
- Required protection: the page gives every message an id; the server keeps the last eight and answers a repeat with the
  saved turn; the page reads the session again before it offers "Try again"
- Failure recovery: "Try again" is safe to press; reloading shows the session as it is
- Regression coverage: `tests/test_http.py`: `test_a_lost_answer_is_fetched_again_with_the_same_id_and_the_line_after_it`,
  `test_the_same_message_sent_five_times_at_once_is_one_turn`; `tests/ui/check_ui.py --only failures`
- Real-device verification: headless Chromium and WebKit on macOS
- Guide update: [api.md, Slow requests](api.md#slow-requests)

### DUCK-2026-12-21-003: Explain stays stuck on "The friend is still answering"

- Status: guarded
- Surface: Explain
- Platforms: all browsers
- Symptom: after a failed message every new one is refused with 409, until the page is loaded again
- Trigger: entry 002 happens to the first half of a turn: the message was judged and saved, its answer was lost, and the
  learner sends again
- Root cause: the server rightly waits for the friend's line, but the open page did not know there was one to fetch;
  only a reload asked for it
- Violated invariant: from every state there is a way on
- Evidence: in commit `b4ee41c`, `say` answers 409 while `pending` is set, and the page asks for a missing line only when it
  opens the session
- Required protection: on a lost answer or this 409 the page reads the session and fetches the missing line, then goes on
- Failure recovery: "Try again" or a reload fetches the line; "I'm done" ends the session from any state
- Regression coverage: `tests/test_web.py`: `test_a_session_left_pending_by_a_restart_still_gets_its_reply`,
  `test_a_review_with_nothing_due_and_a_finish_while_pending`; `tests/ui/check_ui.py --only failures`
- Real-device verification: headless Chromium and WebKit on macOS
- Guide update: [the states of an explanation](figures/states.svg)

### DUCK-2026-12-21-004: Another program on the computer can use the app with the page's token

- Status: guarded
- Surface: the local server
- Platforms: all systems, above all computers with several accounts
- Symptom: none for the learner; another account could read sessions and spend the learner's key
- Trigger: a program on the same computer finds the port and fetches `/`
- Root cause: the token stood in the page, and the page was given to anyone who asked; GET requests needed none at all
- Violated invariant: only the person who started the app can use it
- Evidence: the page of commit `b4ee41c` carried the token in its head
- Required protection: the key is only in the address the start prints; the page trades it for a cookie scripts cannot
  read; the API answers nothing but its health without it
- Failure recovery: stop the app; the next start has a new key
- Regression coverage: `tests/test_http.py`: `test_without_the_cookie_only_health_answers`,
  `test_the_printed_key_opens_a_second_browser_and_a_wrong_one_does_not`, `test_another_website_cannot_press_a_button`
- Real-device verification: macOS, two browsers
- Guide update: [api.md, Who may ask](api.md#who-may-ask)

### DUCK-2026-12-21-005: The recorded demo stops when a button is pressed twice

- Status: guarded
- Surface: the public demo
- Platforms: all browsers
- Symptom: nothing happens any more after a double click on the marked button; no button is marked
- Trigger: a double click on "I'm done" or on another marked button
- Root cause: each press moved the recording on by a step, so the second one skipped an answer that was still needed
- Violated invariant: the marked button always leads on
- Evidence: `demo.js` of commit `b4ee41c` kept the mark on the button until the answer was in, and counted every press on it
- Required protection: the mark goes away with the first press; a second press on the same button is not the next step
- Failure recovery: reload the page
- Regression coverage: `tests/ui/check_demo.py` presses "I'm done" twice with every friend
- Real-device verification: headless Chromium and WebKit on macOS; after a push, `scripts/live_demo.py check --browser`
- Guide update: [demo/README.md](demo/README.md)

### DUCK-2026-12-23-007: A friend goes silent in the last sentence

- Status: guarded
- Surface: Explain in the recorded demo, with Leo
- Platforms: all browsers
- Symptom: the bubble ends with "Where does that 2 end up?", the voice stops one sentence earlier
- Trigger: listening to that line to its end; pressing Send earlier hides it
- Root cause: the page asks for each sentence while it says the one before, and the recorder kept a voice only for what
  the page had asked. The recorded learner answered before the last sentence was asked for
- Violated invariant: every sentence a friend shows in the demo is heard
- Evidence: one of the 190 sentences of the five recordings
- Required protection: the recorder takes the sentences from the answers themselves (`spoken` in
  `scripts/record_demo.py`), and `--fill` finds any that has no voice
- Failure recovery: `scripts/record_demo.py --fill` voices the missing sentence and leaves the others as they are
- Regression coverage: `tests/js/recorded-voices.test.js` cuts every line as the page does and looks for its recording
- Real-device verification: headless Chromium on macOS, a visit that listens to the end
- Guide update: [demo/README.md](demo/README.md)

### DUCK-2026-12-23-002: "Ducklet is not answering" while the server is still at work

- Status: guarded
- Surface: Explain
- Platforms: all browsers
- Symptom: the page says that Ducklet does not answer and offers "Try again", although the server is judging the message
- Trigger: an answer is lost on the way before the server has saved the turn
- Root cause: the page read the session once, straight after the loss; a turn that is still being judged is not in it yet
- Violated invariant: the page says that something failed only when it did
- Evidence: one failed run of `tests/ui/check_ui.py --only failures`; every run of the check below on the page before
- Required protection: the page says that it asks again and repeats the same request for up to 20 seconds; the server does
  a request once, however often it comes, and repeats that waited for a failed one get its answer; a text changed after
  the loss goes out as a message of its own
- Failure recovery: "Try again" is safe to press
- Regression coverage: `tests/ui/check_ui.py --only lost`; `tests/test_http.py`:
  `test_a_message_repeated_while_the_first_is_still_judged_is_recorded_once`,
  `test_repeats_that_waited_for_a_failed_judgement_get_its_answer`
- Real-device verification: headless Chromium and WebKit on macOS
- Guide update: [api.md, Slow requests](api.md#slow-requests)

### DUCK-2026-12-23-006: The page checks use the loudspeaker of the computer they run on

- Status: guarded
- Surface: the page checks and the scripts that open a browser
- Platforms: macOS, with WebKit
- Symptom: other programs that use the microphone are disturbed while the checks run
- Trigger: a visit in WebKit in which the friend speaks
- Root cause: a browser without a window still opens the computer's sound output, and only Chromium has a switch for it
- Violated invariant: a check changes nothing for the person at the computer
- Evidence: the sound process of the check's WebKit held the loudspeaker
- Required protection: `open_browser` in `scripts/pagekit.py` is the only way to open a browser; it puts `silent.js` in
  place of the loudspeaker and the microphone on every page; real sound is played only on Linux without a sound card
- Failure recovery: stop the check
- Regression coverage: `tests/test_silent.py`
- Real-device verification: macOS, who uses sound was read every second during full visits in Chromium and WebKit
- Guide update: [testing.md](testing.md)

### DUCK-2026-12-23-005: The recorded demo stops after a quick press

- Status: guarded
- Surface: the public demo
- Platforms: all browsers
- Symptom: no button is marked any more, and nothing leads on
- Trigger: a press on the right button before it is marked; or a page on which something changes all the time
- Root cause: only a press on a marked button counted, so the steps before it were put behind their answer; and each change
  of the page put off the look for the next button
- Violated invariant: the marked button always leads on
- Evidence: a press on "Act it out" as soon as it is there stops the page before this change after 5 presses
- Required protection: a request that a press makes takes the recording past every step before it; a look that is planned
  is not put off; only the screen that a step belongs to is filled in and marked
- Failure recovery: reload the page
- Regression coverage: `tests/ui/check_demo.py --only trouble`: "early press", "never still" and "old screen"
- Real-device verification: headless Chromium and WebKit on macOS, WebKit on Linux
- Guide update: [testing.md](testing.md)

### DUCK-2026-12-23-003: The recorded demo goes on before the result is read

- Status: guarded
- Surface: the public demo, step Write
- Platforms: slow computers
- Symptom: the failed result and what the friend says about it are gone after a moment; the friend is cut off
- Trigger: a frame that takes a second or more, a voice that starts late, or 75 seconds without a press
- Root cause: the time to read was counted from the answer's arrival, not from the moment it was on the screen; nothing
  waited for the voice; the friend's own offer of help after a long stillness used up the recorded answer to a question
- Violated invariant: the program changes only after the result has been read and heard, or when the visitor presses on
- Evidence: 2 of 20 visits in WebKit on Linux with 4 processors
- Required protection: `demo-read.js` counts from the drawn frame and waits for the voice, for a limited time when a sound
  hangs; the friend's own offer takes nothing from the recording
- Failure recovery: a press on the marked button leads on at any time
- Regression coverage: `tests/ui/check_demo.py --only trouble`: a voice that comes late, frames that come late and a long
  stillness fail on the page before this change; a sound that never ends or does not load and a computer slowed six times
  are played too
- Real-device verification: headless Chromium and WebKit on macOS, WebKit on Linux
- Guide update: [testing.md](testing.md)

### DUCK-2026-12-23-004: One file that does not load spoils the page

- Status: guarded
- Surface: every screen, in the app and in the demo
- Platforms: all browsers; WebKit remembers a failed part of a script for as long as the page lives
- Symptom: an empty page, a page without its colours, "Something went wrong" or no friend
- Trigger: one script, style sheet, picture or recording is lost on the way once
- Root cause: every file was asked for once
- Violated invariant: a file that is there can be used
- Evidence: one visit of 50 met such a file
- Required protection: a file is asked for once more without a word (`retry.js`, `twice` in `dom.js`); when a script still
  does not come, the page loads itself again once, and the demo keeps its place
- Failure recovery: reload the page
- Regression coverage: `tests/ui/check_demo.py --only trouble` loses ten files, one per visit
- Real-device verification: headless Chromium and WebKit on macOS, WebKit on Linux
- Guide update: [testing.md](testing.md)

### DUCK-2026-12-23-001: A friend teaches a wrong calculation

- Status: guarded
- Surface: every line a model writes; seen in the repair of a line in Write
- Platforms: all systems, with an AI service
- Symptom: "29 // 4 gives 6, not 7.25"
- Trigger: a line that shows a tool on a small example of the friend's own
- Root cause: a language model writes a likely number and does not calculate; the checks looked at how much a line gives
  away and never at whether its numbers are right
- Violated invariant: code decides what is right
- Evidence: two of the first five new recordings of the demo, both dropped; one of 60 lines at the same spot
- Required protection: code works out the calculations it can read in a line before the learner sees it, read out of the
  line itself (`src/ducklet/sums.py`)
- Failure recovery: the line is written again with the right result; after three attempts a fixed line is said
- Regression coverage: `tests/test_sums.py`
- Real-device verification: real lines of `claude-sonnet-5-6` on macOS, `results/claude/sums-report.json`
- Guide update: [design.md, section 3](design.md#3-the-turn-pipeline)
