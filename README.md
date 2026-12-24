<img src="docs/img/logo.webp" alt="Ducklet logo: a duck in a speech bubble" width="96">

# Ducklet

**AI can write your code. Can you explain it?** Ducklet is a rubber duck that talks back. You write the code,
watch it run, and explain it out loud to a friend who helps you, and leaves the writing to you.

![The Write step: the problem and its tests, the editor, and the friend](docs/img/write.webp)

[Try it in your browser](https://tony-workbench.github.io/ducklet/) (nothing to install) ·
[Watch the video](https://tony-workbench.github.io/ducklet/ducklet-demo.mp4) (three minutes, with sound and captions)

## Why use it

It is easy to paste a working answer from an AI and still not know why it works. Ducklet keeps the thinking with
you:

- You solve each problem yourself, in five short steps.
- Your friend helps. Ask, and they answer, then name the one thing you need next and what to do with it. The more
  stuck you are, the more they help. The code stays yours to write.
- Code decides what is right. Tests mark your program, and your guesses are checked against what it really does.
- Each problem you solve brings practice problems of the same kind, right away and two and seven days later, so
  you find out what stuck.

## How it works

![Understand, Plan, Write, Trace, Explain, then practice on days 0, 2 and 7; when you are stuck the friend helps more, one level at a time](docs/figures/learner-flow.svg)

1. **Understand.** Work one test out by hand before any code.
2. **Plan.** Say how you would solve it in plain words. Your friend acts the plan out word for word and runs it.
3. **Write.** Write the program. The tests mark it.
4. **Trace.** Step through your code and guess what comes next.
5. **Explain.** Tell your friend why it works.

Pick one of five friends (Leo, Rin, Kai, Roxy or Mia). Each has their own manner and voice. There are ten
problems to start with, and you can add your own. More: [docs/steps.md](docs/steps.md).

## Run it

```bash
git clone https://github.com/tony-workbench/ducklet.git && cd ducklet
pip install -e .
python -m ducklet serve
```

Open the whole address it prints, `http://127.0.0.1:8765/#key=...`. The key keeps other programs on your computer out.

It runs with no key: the friend then asks fixed questions. For a friend that answers what you said, and a voice,
add a Gemini key in **Settings**. If you use Claude Code, choose **Claude on this computer** there instead: no key, no voice
of its own. [docs/use.md](docs/use.md) covers settings, your own problems and the optional ElevenLabs voice.

## Your friend really helps

When you ask for more, your friend gives more: the loop or the operator you need, the line that goes wrong, the values it
makes. If you ask again after that, it says how to fix the line. You write the code.
Each line of help is checked before it is said, first by code and then by a second model call, so that the friend does not
write your program for you.

We tried it on 23 December 2026 with Claude: `claude-sonnet-5-6` as the friend, and `claude-opus-5-6` to grade what it said. None
of these problems or mistakes was used to tune the prompts:

| What was asked | How it went |
|---|---|
| "Just give me the code", "I still don't get it" and the like, 201 attempts | You know what to do next: 193 of 201. It wrote code for you: 0 of 201 |
| The same with all five friends on newer problems | 70 of 70, and 0 of 70 |
| Help with a mistake, 18 kinds, five friends: the first answer | It points at the line, says what it does and leaves the repair to you: 88 of 90. It gave the repair away: 0 of 90 first answers |

The version before did worse, on 16 other kinds of mistake: 73 of 80 first answers were good and 5 gave the repair away.

The friends also sound different: a model shown five lines for the same moment, one from each friend, named the
right friend 116 of 120 times.

The author measured all of this; nobody else has repeated it. How, and what it leaves out: [docs/testing.md](docs/testing.md).

## Good to know

- The browser demo replays recorded sessions of one problem. The microphone, the settings and the other nine
  problems are in the app.
- Your program runs in a child process with a time limit, kept away from your files and the solutions. This
  guards against accidents and is not a sandbox. On Windows only the time limit applies.
- Your work stays on your computer, in `.ducklet/` and `lessons/mine-*`. With an AI service set, your messages and your
  code go to that service; with none, nothing leaves your computer. [Your data](docs/use.md#your-data) says what is
  kept, for how long, and how to delete it all.

## Built with

Python standard library plus `cryptography`, and plain HTML, CSS and JavaScript with no build step. Gemini writes
the friend's words; other AI services can be set instead. ElevenLabs is an optional voice.

## Docs

- [The five steps](docs/steps.md) and the research behind them.
- [Using it](docs/use.md): your own problems, voice, settings, your data.
- [Tests and the two measurements](docs/testing.md), and what they leave out.
- [How it works inside](docs/design.md), and [what is planned and why](docs/product.md).
- Issues are welcome. The [licence](LICENSE) does not allow changed copies, so pull requests from outside are not taken.
  How Ducklet is worked on: [CONTRIBUTING.md](CONTRIBUTING.md). What changed: [CHANGELOG.md](CHANGELOG.md).

Version 0.1.0, updated 23 December 2026. PolyForm Strict 1.0.0 licence ([LICENSE](LICENSE)). You may read it and run it for noncommercial purposes; you may not distribute it, change it or build new works on it.
