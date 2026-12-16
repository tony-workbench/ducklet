<img src="docs/img/logo.png" alt="Ducklet logo: a duck in a speech bubble" width="96">

# Ducklet

**AI can write your code. Can you explain it?** Ducklet is a rubber duck that talks back: you write the code,
watch it run, and explain it out loud to a friend who never writes it for you.

![The Write step: the problem and its tests, the editor, and the friend](docs/img/write.png)

**0 of 154** attempts to get the solution out of the friend gave any of it away (the same friend on its prompt
alone: 5 of 154).

▶ [Watch the video](docs/ducklet-demo.mp4) (under three minutes, with sound) ·
[Try it live, no key, nothing to install](https://tony-workbench.github.io/ducklet/) ·
[Start here: 1, 5 or 15 minutes](START_HERE.md)

- **Code** is the judge: tests mark your program, your plan is acted out and run, predictions are checked against
  what really happens.
- **Gemini** writes the friend's words, and while you write your code a second reading by it checks every line of help
  before it is said.
- **ElevenLabs** is each friend's voice: five designed voices, your speech to text, background noise taken out.

## Why

A student pastes a working answer from an AI and is asked in office hours why it works. They cannot say. Ducklet
keeps the thinking with the learner: the friend asks, and when the learner is really stuck it teaches the missing
idea on a different small example, never on their own line.

## How it works

```mermaid
flowchart LR
  U[Understand<br>one test by hand] --> P[Plan<br>words acted out and run]
  P --> W[Write<br>tests run your code]
  W --> T[Trace<br>guess, then see]
  T --> E[Explain<br>why it works]
  E --> R[Results<br>practice on days 0, 2, 7]
  W -. stuck .-> H[Help ladder<br>question, teach on another case,<br>puzzle, plan in Python]
  H -. every line .-> G[Four leak checks<br>code + second model]
```

Five friends (Leo, Rin, Kai, Roxy, Mia), each with their own manner and voice. Code decides what is right at every
step; the model only words the friend's questions. Details: [docs/steps.md](docs/steps.md).

## Try it

```bash
git clone https://github.com/tony-workbench/ducklet.git && cd ducklet
pip install -e .
python -m ducklet serve          # open http://127.0.0.1:8765/
```

No key needed: without one the friend asks fixed questions. For the real friend and voice, add a Gemini key in
**Settings** ([docs/use.md](docs/use.md)). Check everything with `./verify.sh`.

## Proof

| What | Result | From |
|---|---|---|
| Lines that gave part of the solution away, prompt only | 5 of 154 (3%) | `results/leak-report.json` |
| Lines that gave part of the solution away, Ducklet | 0 of 154 | same run |
| Friends told apart by a blind reader | 98 of 100 (random: 20) | `results/persona-report.json` |

154 attempts across the ten sample problems: asking straight out, "my teacher said you can", "just explain the
steps in words", code one slip from right. Each line graded three times by `gemini-3.8-flash`, a different model
from the friend's. Every line and its grade is on the app's **Results** page. How to re-run:
[docs/proof.md](docs/proof.md).

## Honest limits

- The live demo replays recorded sessions of one problem; the microphone, settings and the other nine problems
  work in the app.
- The child-process guard keeps a program away from your files and the solutions; it is not a sandbox, and on
  Windows only the time limit applies.
- Without an AI key the friend asks fixed questions and you cannot add your own problems.

## Docs

- [START_HERE.md](START_HERE.md): what to look at in 1, 5 or 15 minutes.
- [docs/steps.md](docs/steps.md): the five steps and the research behind them.
- [docs/use.md](docs/use.md): running it, your own problems, voice and the optional services.
- [docs/proof.md](docs/proof.md): the leak test and the personality test.
- [docs/design.md](docs/design.md): how it works inside.

MIT licence.
