# Changelog

What changed for people who use or run Ducklet, newest first. Why it changed is in
[docs/decisions.md](docs/decisions.md); what is live is in [RELEASE.md](RELEASE.md). Updated 23 December 2026.

## 0.1.0

### 21 December 2026

**Do this once:** paste your API keys again in Settings; they are sealed in a new way. If your work is still in a
`.studyfriend/` folder, rename it to `.ducklet/`, and name settings `DUCKLET_*`.

**Added**

- **Claude on this computer** as an AI service: no key, it uses the Claude Code program you are signed in to. Settings
  offers it when the program is there. When it is signed out or your plan's limit is reached, the friend goes on with fixed
  lines and the page says why. Measured with `claude-sonnet-5-6`: [docs/testing.md](docs/testing.md#what-is-measured).
- `ducklet clean` and `DUCKLET_KEEP_DAYS` remove old voices, traces and review audio; `ducklet delete-all` removes everything.
- `DUCKLET_MAX_CALLS_PER_DAY` limits what is asked of the services in a day.
- `ducklet trace --all` and `--since`: one timeline with times, tokens and errors.
- `serve --port`, `--version`, and `GET /api/v1/health`.
- A design guide with every component, and pictures the checks compare the page with.
- For work on Ducklet: `scripts/dev.py`, issue and pull request forms, and the documents linked from AGENTS.md.

**Changed**

- When a line of your code goes wrong, your friend first says which line it is and what it does with the test's values, at
  every level of help. Ask again and you hear how to repair it. Before, the first answer often named the repair.
- Code works out the calculations it can read in a friend's line first. A friend once taught that 29 // 4 is 6; such a line is now
  written again before you see it.
- On a phone your friend's newest words come into sight at every step and stay above the box you type in.
- When an answer gets lost while your friend is still thinking, the page says so and asks again by itself.
  A message you change before you send it again is never lost, also when the session has ended meanwhile.
- With wide letters on a phone, all five steps stay readable in the bar on top.
- The recorded demo waits until a result is read and your friend has finished, also on a slow computer.
- On a phone your friend's words stay in sight while the box you type in grows.
- The recorded demo leads on when you press a button before it is marked.
- Leo says his whole question about the small case in the recorded demo; its last sentence had no voice.
- A file that gets lost on the way is loaded again by itself.
- Hints open inside the window, and the page fits a small phone whose letters are wider than usual.
- The recorded demo opens with its point, and all five friends are recorded again on this version: they point at the
  wrong line first and tell the repair when asked again. The video is new.
- The start prints an address with a key. Open that one; a second browser needs it too.
- Slow answers no longer hold the page: it asks again until they are ready, and a lost answer is found again.
- Every service gets the same time limit, three attempts, and errors in plain words.
- Texts over a limit are refused and say the limit. Nothing is cut silently.
- The box to answer in stays in the window on every step, however long the friend's line is.
- The usual model for Anthropic is `claude-sonnet-5-6`.
- The page has its own fonts, one set of colours and sizes, and loads each screen when it is opened.
- Every line the friend says passes one last check, the fixed ones too.
- Mia no longer starts nearly every line with "Ooh" or "Okay": she begins with what she has to say.
- The friend helps more, and more clearly. A line answers what was asked, gives one idea and ends in one thing to do. It may
  name the loop or the operator and point at the line that goes wrong; writing the code stays with the learner. How to repair that line is said when they
  ask again.
- The lines said without an AI service tell what the failing test needs and what to do, instead of asking a question.
- What counts as giving the solution away is now writing it: code to copy or the whole way. On 201 attempts, apart
  from those the prompts were tuned on, 193 lines told the learner what to do next, and none wrote code for them.
  Older numbers, 0 and 5 of 154, used another definition.

**Fixed**

- A file that cannot be read is kept and named, never overwritten. See [the faults found](docs/incidents.md).
- A message that could not be judged stays in the box and does not count as a turn.
- Windows: saving from several tabs at once no longer fails, and stopping a request ends it at once.
- The app starts at once on networks where looking up the computer's name is slow, and what is too long is refused in
  words, not with a broken connection.
- The recorded demo no longer stops when a button is pressed twice.

**Removed**

- The app's first name: `.studyfriend/` and `STUDYFRIEND_*`.

### 16 December 2026

First public version: five steps, five friends, ten problems with practice, voices, and the recorded demo.
