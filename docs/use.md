# Ducklet: running it and adding your own problems

## What you need

- Python 3.10 or newer ([python.org](https://www.python.org/downloads/)) and git.
- Optional: a Gemini API key, free at <https://aistudio.google.com/apikey>. Without one the app runs on
  built-in rules: fixed questions, no voice, and you cannot add your own problems.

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
4. Open <http://127.0.0.1:8765/> and pick a friend.
5. For the real friend and the voice, open **Settings**. Under **AI service** choose **Gemini**, paste your
   key, and press **Check Connection & Save**.

Optional: to keep the key in a file instead, run `cp .env.example .env` and put it after `GEMINI_API_KEY=`. A
key saved on the Settings page is used first.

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

Everything you write stays in the `.ducklet/` folder on your computer: your programs, conversations, cards and
results. With an AI service set, each message and the problem it is about go to that service, and a recording goes
to the speech service; [design.md, section 10](design.md#10-optional-services) has the list. With no service nothing
leaves the computer. To delete it all, stop the app and delete `.ducklet/`.

## Other settings

These are read from the environment or `.env` when the app starts. The model names are in `.env.example`.

| Variable | Default | What it does |
|---|---|---|
| `DUCKLET_STATE` | `.ducklet` | the folder for your work and the saved keys |
| `DUCKLET_LESSONS` | `lessons` | the folder with the sets of problems |
| `DUCKLET_LLM` | `gemini` with a key, else `mock` | `mock` uses the built-in rules even when a key is set |
| `DUCKLET_THINKING` | `low` | how long Gemini thinks: `minimal`, `low`, `medium` or `high` |
| `DUCKLET_GUARD` | `script` | `model` lets the model read each line for leaks in the Explain talk instead of the key-word rule |
| `DUCKLET_AUDITOR_MODEL` | `gemini-3.8-flash` | grades the lines in the leak test |
| `DUCKLET_TRACE` | off | `1` writes every step of each conversation |
| `DUCKLET_RECORD`, `DUCKLET_REPLAY` | off | a folder to keep each Gemini answer in, and one to answer from with no key |

## Look closer

```bash
python -m ducklet feedback                       # the lines you flagged with "Too much"
python -m ducklet feedback --export flagged/     # also writes them as JSON files under flagged/conversations/
DUCKLET_TRACE=1 python -m ducklet serve      # writes every step of each conversation to .ducklet/traces/
python -m ducklet trace                          # the sessions that have a trace
python -m ducklet trace s-0123456789ab           # one session, step by step
```

A trace line holds the time, the lesson, the friend, your message, what was decided, each draft with the checks
it went through, the line that was said and the tokens used. It never holds a key or a recording.

## More

- [design.md](design.md): how it works, [the rule the friend cannot break](design.md#3-one-turn-sessionpy),
  and [the other AI services](design.md#6-models-and-keys).
- The first-principles questioning follows [rederive](https://github.com/EricJujianZou/rederive), which teaches a
  codebase the same way: pose the problem, add one constraint at a time, never name the answer.

MIT licence.
