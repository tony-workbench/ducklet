# Ducklet: running it and adding your own problems

Version 1.0, updated 21 December 2026, for Ducklet 0.1.0.

## What you need

- Python 3.10 or newer ([python.org](https://www.python.org/downloads/)) and git.
- Optional: an AI service. A Claude plan with [Claude Code](https://claude.com/claude-code) installed and signed in works
  without a key. Or a Gemini API key, free at <https://aistudio.google.com/apikey>. With neither the app runs on
  built-in rules: fixed questions, no voice, and you cannot add your own problems. On the free tier Google may use what
  you send; see [Your data](#at-the-services-you-choose).

## Run it

1. Get the code:
   ```bash
   git clone https://github.com/tony-workbench/ducklet.git
   cd ducklet
   ```
2. Install it. This adds one package, `cryptography`, which encrypts your API key on disk:
   ```bash
   pip install -e .
   ```
3. Start it:
   ```bash
   python -m ducklet serve
   ```
4. Open the whole address it prints, `http://127.0.0.1:8765/#key=...`, and pick a friend. The key is new at every start and
   keeps other programs on your computer out. A second browser needs the same address once. If the port is taken,
   start with `serve --port 8770`.
5. For the real friend and the voice, open **Settings**. Under **AI service** choose **Gemini**, paste your
   key, and press **Check Connection & Save**. With Claude Code on this computer you can choose **Claude on this
   computer** instead: no key, and it counts towards your Claude plan. It has no voice; add ElevenLabs for that.

Optional: to keep the key in a file instead, run `cp .env.example .env` and put it after `GEMINI_API_KEY=`. A
key saved on the Settings page is used first. Ducklet never puts a key in your system's key store.

## What to do first

1. On **Problems**, **Start here** lists ten problems from easy to hard. Press the first one.
2. Work a test by hand, say your plan, write it, trace it, and explain it, as in [the five steps](steps.md).
3. Type, or hold the talk button and speak. With a voice service your friend talks back.
4. **Skill map** on the Problems page lights a skill (loops, recursion, dictionaries and so on) once you solve a
   problem that uses it again, two or seven days later, with no answer shown. It also shows how the tests and
   your predictions went across every problem that uses it.
5. **Results** leads with how many of those later practice problems you solved on your own.
6. Review cards for the parts you could not explain yet come back under **Cards**.

In **Settings** you can also choose what language your friend speaks (**Friend speaks**), sounds, and listening
reactions. Your friend always asks from first principles; that is not a setting.

## Your own problems

- **In the app:** on **Problems**, press **Add your own code**, give it a name, say what it should do, and paste
  a program that works. Tests are made from your program, then you write it again from its first line. Needs the
  AI service.
- **Your course's homework:** put the homework pages (Markdown) in a folder under `lessons/` and turn every
  solution program on them into a problem:
  ```bash
  python -m ducklet code-lessons lessons/mine-homework
  ```
  Each Python program that is on the page word for word becomes a problem in `lessons/mine-code/`, with its
  points, its tests and the first line you start from, all made from it. Needs the AI service.
- **By hand:** a problem is a Markdown file in a set folder under `lessons/`, with `# Title`, `## The problem`
  and `## Your code` holding the solution in a `python` block. Then write its points, tests and first line:
  ```bash
  python -m ducklet prep lessons/mine-code/average.md
  ```
  Each test is made by running your solution, so its expected output is what the solution really prints. Needs
  the AI service.
- To choose the problems for **Start here**, put a `path.json` in the set folder:
  `{"path": ["first-problem", "second-problem"]}`.

The **Problems** page lists every problem that has a program and tests. Sets named `mine` or `mine-<name>` are
ignored by git. `lessons/samples/` has the ten problems that come with Ducklet.

## Optional services

None of these is needed, and each stays off until you set it up.

- **ElevenLabs voice.** In **Settings**, under **Voice**, choose **ElevenLabs**, paste an ElevenLabs API key and
  press **Check & Save**. Then make one voice per friend, once, each described so that no two sound alike:
  ```bash
  python scripts/design_voices.py --dry-run    # shows the description for each friend, sends nothing
  python scripts/design_voices.py              # makes the voices; uses the saved key or ELEVENLABS_API_KEY in .env
  python scripts/design_voices.py --use mia=<voice id>,leo=<voice id>   # or use voices your account already has
  ```
  Making a voice needs a paid ElevenLabs plan. On the free plan, save the ids of voices from your voice list with `--use`.
  The friend's lines and what you say into the microphone then go to ElevenLabs instead of Gemini.
  To take background noise out of your recordings before they are heard, tick **Clean up background noise**
  under **Voice** and press **Check & Save**.
  Each recording then goes to the ElevenLabs Voice Isolator first, which is billed by the minute and adds a
  moment before your words are heard.
- **Review audio.** Needs the ElevenLabs key and voices above, and [ffmpeg](https://ffmpeg.org/download.html).
  Makes one MP3 of about two minutes: your friend asks each review card due today and you answer out loud in
  the pause; then, for parts you explained well on your own, your friend names the part and you hear your own
  words for it, in your own voice:
  ```bash
  python -m ducklet review-audio --sample my-voice.m4a   # the first time: makes your voice from a minute of you speaking
  python -m ducklet review-audio                         # writes .ducklet/review-<date>.mp3
  python -m ducklet review-audio --minutes 4 --out review.mp3
  ```
  Use only a recording of your own voice. Without your own voice it leaves your words out. With no card due, you hear only your own words.
- **Cue sounds from ElevenLabs.** The page makes its chime, end phrase and room tone itself. To use sounds made
  by ElevenLabs Sound Effects instead:
  ```bash
  python scripts/make_sounds.py --dry-run          # prints the three prompts, sends nothing
  python scripts/make_sounds.py                    # makes the sounds that are missing; uses the saved key or ELEVENLABS_API_KEY in .env
  python scripts/make_sounds.py --only room        # makes one sound again
  ```
  The files go to `src/ducklet/ui/assets/sounds/`. Reload the page; a sound whose file is missing keeps the page's own.

[design.md, section 10](design.md#10-optional-services) says what each service is sent.

## Your data

Nothing is sent to the makers of Ducklet: there is no account and no server of ours.

### On your computer

| What | Where | How long | `delete-all` |
|---|---|---|---|
| Your programs, explanations, cards, flags | `.ducklet/`: `code/`, `sessions/`, `cards.json`, `feedback.jsonl` | until you delete them | yes |
| Problems you added, and copies of programs you explained | `lessons/mine`, `lessons/mine-*` | until you delete them | yes |
| The friend's spoken lines, review audio, traces | `.ducklet/`: `audio/`, `review-*.mp3`, `traces/` | until you delete them, or `DUCKLET_KEEP_DAYS` days | yes |
| Choices, saved keys (sealed) and the file that opens them, count of requests today | `.ducklet/`: `settings.json`, `ai.json`, `voice_settings.json`, `secret.key`, `usage.json` and others | until you delete them | yes |
| Sound and reaction switches | your browser's storage for this address | until you clear it | no: clear the site data in the browser |
| A key in a file | `.env` | until you delete it | no: delete the line |
| Files you asked for elsewhere: `feedback --export`, `review-audio --out`, `DUCKLET_RECORD` | where you put them | until you delete them | no: delete them there |
| Your recordings of your own voice | only the browser tab | until the tab closes or reloads | nothing is kept |

```bash
python -m ducklet clean --days 30          # counts the voices, traces and review audio older than that
python -m ducklet clean --days 30 --yes    # removes them
python -m ducklet delete-all               # counts everything above that says yes
python -m ducklet delete-all --yes         # removes it, for good
```

On macOS and Linux only your user account can open the files in `.ducklet/`. Windows has no such file modes: there everyone who
can open the folder Ducklet is in can open them too, the saved keys and the file that opens them included. On a shared
Windows computer, keep Ducklet inside your own user folder.

Stop the app before `delete-all`. How to keep a copy first: [LOCAL_DEV.md](../LOCAL_DEV.md#keep-a-copy-of-your-work).

If a file cannot be read, Ducklet keeps it as `<name>.damaged-<time>` and tells you, and goes on without it.

### At the services you choose

| Service | Gets | What it does with it |
|---|---|---|
| Gemini | your messages, code and the problem; the lines to be spoken; your recordings when you talk | [Gemini API terms](https://ai.google.dev/gemini-api/terms). **On the free tier Google may use it to improve its products and people may read it**, so send nothing private or confidential. On the paid tier it is not used that way and is logged for a limited time to find abuse |
| Anthropic | your messages, code and the problem | [Commercial terms](https://www.anthropic.com/legal/commercial-terms) |
| Claude on this computer (the `claude` program you are signed in to) | your messages, code and the problem go to Anthropic, on your own account. The program itself adds your account's e-mail address, your system, a temporary folder's name and the date. Ducklet never shows or saves these. No other file of yours is sent, also when a text names one | the terms of your Claude plan: [Consumer terms](https://www.anthropic.com/legal/consumer-terms), or your organisation's. Whether chats may train models is a [setting of your account](https://claude.ai/settings/data-privacy-controls) |
| OpenAI, or another service at an address you enter | the same | [OpenAI's policies](https://openai.com/policies/), or those of whoever runs that address. A model on your own computer keeps it there |
| ElevenLabs | the lines to be spoken; your recordings; a sample of your voice if you give one | [Terms](https://elevenlabs.io/terms-of-use) and [privacy policy](https://elevenlabs.io/privacy-policy). It may keep them; not keeping them is [an enterprise setting](https://elevenlabs.io/docs/eleven-api/resources/zero-retention-mode) |

The links were checked on 21 December 2026; terms change. `delete-all` does not reach a service: delete what it kept, and
any voice made there, in your account with it. With no service set, nothing leaves your computer. The exact list of what each
request holds is in [design.md, section 6](design.md#6-models-and-keys).

## Other settings

These are read from the environment or `.env` when the app starts; a value that is not allowed stops the start and is named.
The model names are in `.env.example`. How long texts may be: [api.md](api.md#limits).

| Variable | Default | What it does |
|---|---|---|
| `DUCKLET_STATE` | `.ducklet` | the folder for your work and the saved keys |
| `DUCKLET_LESSONS` | `lessons` | the folder with the sets of problems |
| `DUCKLET_LLM` | `gemini` with a key, else `mock` | `gemini`, `anthropic`, `openai`, `claude-cli` (Claude on this computer, no key), or `mock`: the built-in rules even when a key is set |
| `DUCKLET_THINKING` | `low` | how long Gemini or Claude on this computer thinks: `minimal`, `low`, `medium` or `high` |
| `DUCKLET_GUARD` | `script` | `model` lets the model read each line for leaks in the Explain talk instead of the key-word rule |
| `DUCKLET_AUDITOR_MODEL` | `gemini-3.8-flash`; with Claude `claude-sonnet-5-6` | grades the lines in the help test |
| `DUCKLET_KEEP_DAYS` | `0`, keep all | removes voices, traces and review audio older than this at each start |
| `DUCKLET_MAX_CALLS_PER_DAY` | `0`, no limit | how many requests a day may go to the services; after that the friend uses fixed lines or says so |
| `DUCKLET_KEEP_ALIVE` | `1` | `0` opens a new connection for each request, for networks that drop idle ones |
| `DUCKLET_TRACE` | off | `1` writes what happened at each step, without any texts; `text` writes the texts too |
| `DUCKLET_RECORD`, `DUCKLET_REPLAY` | off | a folder to keep each Gemini answer in, and one to answer from with no key |

## Look closer

```bash
python -m ducklet feedback                       # the lines you flagged with "Too much"
python -m ducklet feedback --export flagged/     # also writes them as JSON files under flagged/conversations/
DUCKLET_TRACE=1 python -m ducklet serve          # writes what happened at each step to .ducklet/traces/, without texts
DUCKLET_TRACE=text python -m ducklet serve       # the same, with your messages and the friend's lines and drafts
python -m ducklet trace                          # the sessions that have a trace
python -m ducklet trace s-0123456789ab           # one session, step by step
python -m ducklet trace --all --since 30         # everything of the last half hour, in order
```

A trace line holds the time, the lesson, the friend, what was decided, which checks each draft went through and what they
said, and the tokens used. With `text` it also holds your message, the drafts and the line that was said. It never holds a
key or a recording.

Is it running? `curl http://127.0.0.1:8765/api/v1/health` answers with the version. When something does not work:
[LOCAL_DEV.md](../LOCAL_DEV.md#when-something-does-not-work).

## More

- [design.md](design.md): how it works, [the rule the friend cannot break](design.md#3-one-turn-sessionpy),
  and [the other AI services](design.md#6-models-and-keys).
- The first-principles questioning follows [rederive](https://github.com/EricJujianZou/rederive), which teaches a
  codebase the same way: pose the problem, add one constraint at a time, never name the answer.

PolyForm Strict 1.0.0 licence.
