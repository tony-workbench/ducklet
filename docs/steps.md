# Ducklet: the five steps

You pick one of five friends (Leo, Rin, Kai, Roxy or Mia), each with their own manner and voice, and a problem. Your
friend never writes your code. When you are stuck they notice and help more, up to teaching the idea you are
missing on a different small example, and step back as you get going. Code decides what is right: your tests
pass or they don't, and what you predict is checked against what your program really does.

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

   ![The Trace step: your code, the frames and objects, and the friend's question](img/trace.png)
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

   ![The Explain step: your code, the conversation, and the friend's thoughts](img/explain.png)

When you press **I'm done**, the last page shows:
- one sentence on how it went, and the line to look at again;
- your code, with each part's margin coloured by how well you explained it;
- your tests, and every prediction next to what the code really did;
- your own words for each part you explained, and review cards for the rest.

Your friend reacts as you go: a cheer when every test passes or a prediction is right, a surprised "oh" when it
is wrong.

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
page; see [proof.md](proof.md).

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

MIT licence.
