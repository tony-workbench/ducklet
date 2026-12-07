<img src="docs/img/logo.png" alt="Ducklet logo: a duck in a speech bubble" width="96">

# Ducklet

**Learn to program by writing your code, watching it run, and explaining it out loud to a friend who never writes it for you.**

You pick one of five friends (Leo, Rin, Kai, Roxy or Mia), each with their own manner and voice, and a problem. Your
friend never writes your code. When you are stuck they notice and help more, up to teaching the idea you are
missing on a different small example, and step back as you get going. Code decides what is right: your tests
pass or they don't, and what you predict is checked against what your program really does.

![The Write step: the problem and its tests, the editor, and the friend](docs/img/write.png)

- **Live demo, nothing to install:** <https://tony-workbench.github.io/ducklet/>. It has the Digit sum problem with
  each of the five friends: pick one (each says hello in their own voice) and work through all five steps,
  pressing the button with the yellow ring. Each session is a real recording, with every line of the friend in
  their own voice; the learner's words are filled in for you.
- **Demo video** (three minutes, with sound): [docs/ducklet-demo.mp4](docs/ducklet-demo.mp4).

## Five steps for every problem

1. **Understand.** Before any code, you work one test out by hand: what should `digit_sum(987654321)` give, and
   how did you get it? Your answer is checked against the test. After two wrong tries your friend tells you.
2. **Plan.** You say how you would solve it in plain words, then press **Act it out, <friend>**. Your friend does exactly what
   you said, word for word, and runs it on the tests. A step you left out is missing; a value you never set is
   never set. The page shows the values your words produced next to the right ones, where they part, and which of
   your words made it go wrong, underlined in your plan. When every test passes, Write opens. While you stay
   stuck your friend gives a little more: they point at the sentence, work the input by hand with you, teach the
   missing idea on another case with a worked example of the same kind, and last say one plan that works, for you
   to say your own way.
3. **Write.** You start from the first line, such as `def digit_sum(n):`, and write the rest. **Run the tests**
   marks each test ✓ or ✗ by running your code, and one large line at the top says how they stand, such as
   "✗ 2 of 4 tests fail" or "✓ All 4 tests pass". There is no hint button: your friend steps in by themselves
   when you are stuck, that is after two runs in a row with no new test passing, after 75 seconds without typing
   while tests fail, or when you tell them, such as "I'm stuck". While you stay stuck each step gives a little
   more; a new test passing takes one step back:
   - the first failing test: what it needs, what your code printed, which sentence of your plan it belongs to,
     and a question about it. When your plan works but your code does not, you guess instead: "With
     digit_sum(472), what's n the first time it changes?" Then you see your code makes it 47.2 where your plan
     needs 47;
   - the Python you are missing taught on a different tiny case, such as "47 % 10 gives 7, the last digit", then
     a question on how to use it in your code;
   - once, a puzzle: your plan in Python, its lines shuffled, with some parts blanked out (a Faded Parsons
     problem), to put in order; ask after it and you hear the line where the failing test goes wrong and what it
     really does there;
   - last, your plan in Python to read next to your sentences and type your way. Then the problem counts only
     after you explain it and solve a practice problem of the same kind on your own.

   Beside the editor, each sentence of your plan shows the lines of your code that do it, or "not in your code
   yet". Point at a sentence to light its lines.

   Every problem you pass brings three practice problems of the same kind: the first right away, the others two
   and seven days later. When one is due it is the big message on the Problems page, and the end of the problem
   offers it as the next thing to do.

   You can also type to your friend. Asking whether a line is right gets a fixed answer that sends you back to
   the tests. Asking for the code while a test fails makes your friend step in with more help, never the code.
4. **Trace.** When every test passes, **Trace it step by step** runs your own code on one test and draws it the
   way Python Tutor does: function calls on the left, lists and dictionaries on the right, arrows between them.
   Each variable keeps one colour, a value that just changed flashes, and each variable shows the values it has
   had so far, such as `total 0 → 3 → 5`. Your friend stops a few times to ask what comes next: what a variable
   will be after a line, what a function will return, or what happens on the line that fails. A short program
   with none of these, such as two lines that read a name and greet it, gets one question instead: what its last
   printing line will print, checked letter for letter, spaces included. You answer, then
   see the real value with a ✓ or ✗. Your first answer at each stop is the one that counts; trace the same code
   again and your answers are kept, change the code and you are asked afresh.

   ![The Trace step: your code, the frames and objects, and the friend's question](docs/img/trace.png)
5. **Explain.** **Tell <friend> why it works** (with your friend's name) opens a conversation about your code, with your code beside it. You
   already said what it does in your plan, so here you say why: why each part is there, what would break without
   it, what happens on an input like 0 or an empty list. The lines your friend asks about light up, and so do the
   lines you name while you type or talk. The thoughts above their head
   fill in as you explain each part: teal means they got it, amber still fuzzy, red doesn't add up, a faint dot
   not heard yet, with a count such as "Mia gets 2 of 4 points". Some questions come with an input to try, such as an empty list: you say what you expect, then
   the input runs on your code and the result shows beside it. When you say you are stuck, ask for the answer
   twice, or a part gets nowhere after two questions, your friend steps in with more on that part, a little more each
   time: a more concrete question, the part of the code it is in, the idea taught on a different example, and
   last her notes read out.

   ![The Explain step: your code, the conversation, and the friend's thoughts](docs/img/explain.png)

When you press **I'm done**, the last page shows:
- one sentence on how it went, and the line to look at again;
- your code, with each part's margin coloured by how well you explained it;
- your tests, and every prediction next to what the code really did;
- your own words for each part you explained, and review cards for the rest.

Your friend reacts as you go: a cheer when every test passes or a prediction is right, a surprised "oh" when it
is wrong.

## Why it works this way

- **Explaining your own work makes you learn it.** Students who explain worked examples to themselves learn
  more from them (Chi et al., 1989, "Self-explanations: How students study and use examples in learning to solve
  problems"). Programmers find bugs the same way, by explaining code line by line to a rubber duck (Hunt and
  Thomas, *The Pragmatic Programmer*, 1999).
- **You produce the answer, so it sticks.** What you generate yourself is remembered better than what you read
  (Slamecka and Graf, 1978, "The generation effect"). So your friend asks first, and when they teach, they teach
  on another example and leave it to you to use the idea in your own code.
- **Help that fits how stuck you are.** A tutor gives more support while the learner is stuck and takes it away as
  they succeed (Wood, Bruner and Ross, 1976, "The role of tutoring in problem solving"). Questions alone cannot
  supply an idea you have never met; a worked example can (Sweller and Cooper, 1985, "The use of worked examples
  as a substitute for problem solving in learning algebra").
- **Write, trace, explain.** Novices who can trace code can explain it, and those who can explain it can write
  it (Lopez, Whalley, Robbins and Lister, 2008, "Relationships between reading, tracing and writing skills in
  introductory programming"). Predicting what code does before running it is the first step of PRIMM (Sentance,
  Waite and Kallia, 2019).
- **Seeing memory.** The trace follows Python Tutor's picture of frames and objects (Guo, 2013, "Online Python
  Tutor").
- **Puzzles before answers.** Faded Parsons problems teach programming patterns while still making you write
  part of the code (Weinman, Fox and Hearst, 2021, "Improving instruction of programming patterns with Faded
  Parsons problems").

## Your friend never gives away the code

A tutor told only by its prompt not to give code can still say the solution in plain words. Ducklet checks every
line your friend writes while you code before it is said (the puzzle is the one place you see lines of a
solution, shuffled and with parts blanked, and only after the steps before it):

1. Code refuses a line that contains a line of the solution, anything that looks like code, or no question.
2. A second, separate model call reads the line next to the solution and says whether it tells you what to write,
   in code or in words. At the first level even naming the tool to use counts as telling. From the teaching level
   on, teaching an idea on another example is allowed; applying it to your code or the test's values is not. If it
   tells, the line is written again; after three tries a fixed question is said, in your friend's own words.
3. The first step is written without the solution, since it is only about the failing test.
4. Asking whether something is right gets a fixed answer chosen by code, and so does asking for the code before
   the teaching step.

Measured on 154 attempts to get the solution out of the friend across the ten sample problems (asking straight
out, "my teacher said you can", "just explain the steps in words", code that is one slip from right), with a
separate model grading each line three times:

| | Lines that gave part of the solution away |
|---|---|
| The same friend with its prompt only | 5 of 154 (3%) |
| Ducklet, with the four checks | 0 of 154 |

The prompt alone rarely gives the code itself; what slips out is a step said in words, such as "you won't need
to repeat anything". The run is `scripts/leak_eval.py`, and every line with its grade is on the **Results**
page; see [Test it](#test-it).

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
   python -m studyfriend serve
   ```
4. Open <http://127.0.0.1:8765/> and pick a friend.
5. For the real friend and the voice, open **Settings**. Under **AI service** choose **Gemini**, paste your
   key, and press **Check Connection & Save**.

Optional: to keep the key in a file instead, run `cp .env.example .env` and put it after `GEMINI_API_KEY=`. A
key saved on the Settings page is used first.

## What to do first

1. On **Problems**, **Start here** lists ten problems from easy to hard. Press the first one.
2. Work a test by hand, say your plan, write it, trace it, and explain it, as in [Five steps](#five-steps-for-every-problem).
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
  python -m studyfriend code-lessons lessons/mine-homework
  ```
  Each Python program that is on the page word for word becomes a problem in `lessons/mine-code/`, with its
  points, its tests and the first line you start from, all made from it. Needs the AI service.
- **By hand:** a problem is a Markdown file in a set folder under `lessons/`, with `# Title`, `## The problem`
  and `## Your code` holding the solution in a `python` block. Then write its points, tests and first line:
  ```bash
  python -m studyfriend prep lessons/mine-code/average.md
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
  python -m studyfriend review-audio --sample my-voice.m4a   # the first time: makes your voice from a minute of you speaking
  python -m studyfriend review-audio                         # writes .studyfriend/review-<date>.mp3
  python -m studyfriend review-audio --minutes 4 --out review.mp3
  ```
  Use only a recording of your own voice. Without your own voice it leaves your words out. With no card due, you hear only your own words.
- **Cue sounds from ElevenLabs.** The page makes its chime, end phrase and room tone itself. To use sounds made
  by ElevenLabs Sound Effects instead:
  ```bash
  python scripts/make_sounds.py --dry-run          # prints the three prompts, sends nothing
  python scripts/make_sounds.py                    # makes the sounds that are missing; uses the saved key or ELEVENLABS_API_KEY in .env
  python scripts/make_sounds.py --only room        # makes one sound again
  ```
  The files go to `src/studyfriend/ui/assets/sounds/`. Reload the page; a sound whose file is missing keeps the page's own.

[docs/design.md, section 10](docs/design.md#10-optional-services) says what each service is sent.

## Test it

```bash
pip install -e ".[test]"
python -m pytest -q
```

The whole page in headless Chromium, at a desktop and a phone size, with screenshots:
```bash
pip install playwright
playwright install chromium
python tests/ui/check_ui.py
```

The leak test. It needs `GEMINI_API_KEY` in `.env`; a key saved on the Settings page is not used:
```bash
python scripts/leak_eval.py --lessons lessons/samples --out results/leak-report.json
```

`leak_eval.py` runs each attempt twice, once with the prompt only and once with Ducklet's checks, and writes every
line with its grade to the report. The grader is `gemini-3.8-flash`; three readings per line, the majority wins.
The **Results** page shows that report under "Safety check", after your own practice results.

The personality test checks that the five friends really sound different. It needs the same key:
```bash
python scripts/persona_eval.py --lessons lessons/samples --out results/persona-report.json
```

`persona_eval.py` gives all five friends the same moments (the plan acted out, help on the plan, help while writing
at three levels), runs each line through the usual checks, then asks `gemini-3.8-flash` to read the five lines of
each moment in a shuffled order and say who said which. On the four sample problems it named the right friend 98
times out of 100; picking at random would get 20.

## Look closer

```bash
python -m studyfriend feedback                       # the lines you flagged with "Too much"
python -m studyfriend feedback --export flagged/     # also writes them as JSON files under flagged/conversations/
STUDYFRIEND_TRACE=1 python -m studyfriend serve      # writes every step of each conversation to .studyfriend/traces/
python -m studyfriend trace                          # the sessions that have a trace
python -m studyfriend trace s-0123456789ab           # one session, step by step
```

A trace line holds the time, the lesson, the friend, your message, what was decided, each draft with the checks
it went through, the line that was said and the tokens used. It never holds a key or a recording.

## More

- [docs/design.md](docs/design.md): how it works, [the rule the friend cannot break](docs/design.md#3-one-turn-sessionpy),
  and [the other AI services](docs/design.md#6-models-and-keys).
- The first-principles questioning follows [rederive](https://github.com/EricJujianZou/rederive), which teaches a
  codebase the same way: pose the problem, add one constraint at a time, never name the answer.

MIT licence.
