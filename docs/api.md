# Ducklet: the API

Version 1.0, updated 21 December 2026, for Ducklet 0.1.0. What the page can ask the server for. The code is
`routes.py` (addresses and fields), `web.py` (who may ask), `limits.py` and `errors.py`. It serves this page only and
may change with any version.

JSON in and out, under `/api/v1`.

## Who may ask

1. The server listens on the loopback address and refuses another `Host` header (`wrong_host`).
2. Its start prints `http://127.0.0.1:8765/#key=...`. The page sends the key once to `POST /unlock` and gets the
   cookie `ducklet-<port>`, which no script can read. Without it every address but `/health` answers 401 `locked`.
3. A POST also needs the header `X-Ducklet: 1` (`stale_page`) and, when the browser names an `Origin`, the server's own
   (`wrong_origin`).

Every answer has a strict Content-Security-Policy. The page puts lesson and learner text on screen as text, never as
HTML. Media can be fetched in byte ranges; texts are compressed when the browser takes it.

## Addresses

| Method and path | Does |
|---|---|
| GET `/health` | `{ok, version}`; needs no cookie |
| POST `/unlock` `{key}` | trades the printed key for the cookie |
| GET `/lessons` | the problems with progress and due counts, `path`, `passed`, `skills`, `practice`; the saved friend and voice; `service`, `can_talk`, `trace`; `damaged` and `attempts_damaged` (files that could not be read) |
| GET `/jobs/<id>` | the answer of a background job (below) |
| POST `/page-error` `{kind, at}` | notes an error of the page's own code by its kind and place, never its message |

### A problem

| Method and path | Does |
|---|---|
| POST `/code` `{lesson, friend, fresh?}` | goes on with the latest attempt at a problem, or starts one. `fresh` starts a new one, unless nothing was done in the open one yet |
| GET `/code/<cid>` | the attempt as the page shows it |
| POST `/code/<cid>/understand` `{said, how?}` | marks the answer worked out by hand: `{mark, expect, said, done}`; `expect` is empty until it is right or two tries are used |
| POST `/code/<cid>/plan` `{plan}` | acts the plan out and runs it on the tests: `{act, results, said, done, help}` |
| POST `/code/<cid>/run` `{code}` | runs every test: `{results, rewards, said}` |
| POST `/code/<cid>/help` `{code, message?, idle?}` | answers a typed message, or steps in with one level more: `{text, step, why, puzzle?, results}` |
| POST `/code/<cid>/puzzle` `{order}` | which puzzle lines are in place: `{right, done}` |
| POST `/code/<cid>/match` | each plan sentence's lines in the code: `{sentences, lines}`; `lines` is null when no model can tell |
| POST `/code/<cid>/probe` `{said}` | marks the guess of "Guess, then see": `{mark, real, plan, said}` |
| POST `/code/<cid>/trace` `{test}` | the trace of one test with its stops |
| POST `/code/<cid>/predict` `{stop, said}` | marks one prediction: `{answer, mark, said}` |
| POST `/code/<cid>/explain` `{friend?}` | makes the explained lesson and starts its session: `{session}` |
| POST `/code/add` `{title, problem, code}` | adds a problem of the learner's own; needs an AI service |

Trace and Explain answer 409 `not_passed` until every test passes.

### An explanation

| Method and path | Does |
|---|---|
| POST `/sessions` `{lesson, friend, review?}` | starts one and returns it with the hello line. A problem with tests is refused with 409: only the learner's own explained copy can be explained |
| GET `/sessions/<sid>` | the session as the page shows it |
| POST `/sessions/<sid>/say` `{text, two_step?, spoken?, request_id?}` | one turn. With `two_step` only the judgement: the map changes and `pending` is true. `spoken` is the timings of a spoken turn. The last 8 `request_id`s are kept, and the same one again returns the same turn. `requests` in the answer lists them |
| POST `/sessions/<sid>/reply` | the friend's line for a two-step turn; asked again, the line that is there |
| POST `/sessions/<sid>/finish` | ends it, also while a turn is still being judged; returns the map and the cards |
| POST `/sessions/<sid>/flag` `{index}` | flags the friend's line at that place in the log as "Too much", or takes the flag away |
| POST `/sessions/<sid>/seen` `{turn, ms}` | when the line was on the screen, for the trace |
| GET `/cards?due=1`, POST `/cards/grade` `{id, knew}`, POST `/cards/decline` `{id}` | review cards; only a card marked `hesitant` can be declined |

When a message could not be judged, `/say` answers 200 with `again: true`: the turn did not count and the page keeps
the words.

### Settings, voice, results

| Method and path | Does |
|---|---|
| GET, POST `/settings` | friend, voice, `speak` (`en`, `zh` or `same`), `ai` (the AI service), `voice_settings` (ElevenLabs) |
| POST `/settings/check`, `/settings/check/elevenlabs` | one small request with the saved key |
| POST `/speak` `{text, friend, mood?}` | the line as WAV, kept by hash |
| POST `/speak/stream` `{text, friend, mood?}` | `{url}` of the line while ElevenLabs is still making it, or `{url: null}` |
| GET `/voice/<ticket>` | that line as MP3, each piece as it comes; a ticket lives ten minutes |
| POST `/transcribe?session=` (audio body) | `{text, words}`; `words` is null through Gemini |
| GET `/results` | the learner's practice problems and the help test report: when it was made, its cases, both scores with their rates, its limits, and for each row the lesson, the level and the verdicts |

## A session as the page gets it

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

`held` lists the drafts refused in this turn, with the reason and never the draft. `hint` is what the friend holds up
when they last stepped in; `help` is the point more help would be about and the level already used on it. A point's
`name` is null until the point is clear or the session is over. A session about the learner's program also has `code`,
`lines` on each map row, and `try` or `run` on the line. `flagged` lists the lines flagged as "Too much". A finished
session also has `mastery`, `cards` and `recap` ([design.md, section 5](design.md#5-after-the-session)).

## Limits

One source, `limits.py`; the page holds its share in `ui/limits.js` and a test compares the two. What is over a limit
is refused with `too_long`, never cut.

| What | Limit |
|---|---|
| A message to the friend | 4,000 characters |
| Words sent along with the program while writing | 500 |
| A plan | 3,000 |
| A program | 20,000 |
| An answer by hand, a guess | 200 |
| How it was worked out, a prediction | 500 |
| Title, text of an added problem | 80, 4,000 |
| A lesson page given to `prep` or `code-lessons` | 60,000 |
| A line that is read out | 600 |
| A JSON request, a recording, a service's answer | 256 KB, 8 MB, 8 MB |
| One explanation | 12 messages of the learner |
| One request, all its model calls and waits | 30 s; 180 s for making a problem, starting Explain, and a model at an `http://` address |
| Attempts at one piece of text | 3 |
| One run of the learner's program | 4 s, 3 s of CPU, 1 MB per file, 512 MB of memory (Linux only), 4 runs at once |
| One trace | 400 steps |
| Background jobs | 8 at once, 32 waiting |

## Errors

Every error is `{"error": "<words for the learner>", "code": "<machine name>"}`. The words never hold a service's own
text, a file name or the learner's text.

| Status | Code |
|---|---|
| 400 | `bad_request`, `too_long` |
| 401 | `locked` |
| 403 | `wrong_host`, `wrong_origin`, `stale_page` |
| 404 | `not_found`, `unknown_job`, `no_voice` (this friend has no ElevenLabs voice yet) |
| 405 | `method_not_allowed`, with an `Allow` header |
| 409 | `no_program`, `signed_out` (Claude on this computer), `conflict`, `not_passed`, `changed`, `busy` (the last message is still being answered), `nothing_due`, `session_over`, `card_changed`, `no_key`, `no_voice` |
| 413 | `too_long` (the request itself) |
| 422 | `unusable` |
| 429 | `daily_limit`, `usage_limit` (the Claude plan) |
| 500 | `internal` |
| 502 | the service failed: `key_refused`, `no_access`, `no_model`, `quota`, `unreachable`, `bad_address`, `bad_request`, `bad_answer`, `attempts`, `stopped` |
| 503 | `busy`, `storage`, `newer_format`, `unavailable` |
| 504 | `timeout` |

The plan, Explain and Add your own code answer 503 with the service's code when the service fails there: nothing was
saved and the same request can be sent again. When the chosen service has no key, the plan, help, match and Explain answer
409 `no_key`; Run still runs the tests, only without help from the friend.

A help answer with a fixed line has `trouble` when only the learner can change the reason: a refused key, a limit, no
`claude` program. It is the sentence the page shows.

## Slow requests

A POST with `Prefer: respond-async` is answered at once with 202 and `{job, status}`. `GET /jobs/<id>` answers 202
until the work is done, then gives the route's own status and body (`audio/wav` for a finished `/speak`). An answer is kept for ten minutes. The page asks
after 150 ms, then every 300 ms, and gives up after 180 s.

When an answer to `/say` or `/reply` is lost on the way, the page says "No answer yet. Asking again…" and reads the session.
If it was done, the page goes on from there. Otherwise it repeats the request with the same `request_id`. A repeat waits for
the first one to end and gets its result: the same turn, or the same failure when no model could judge the message. A repeat
that comes after such a failure is judged anew, because nothing was recorded. New tries start for 20 seconds, then the page
offers "Try again", which keeps the `request_id` as long as the text is the same.

A changed text is a new message with a new `request_id`. When the first one had been taken after all, the server answers 409
`busy`; the page finds the first one in `requests`, shows its turn, and sends the new text after the friend's line. Any other
409 `busy`, such as a message from another window, is shown at once.
