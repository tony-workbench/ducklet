# Ducklet: the five steps

Version 1.1, updated 22 December 2026, for Ducklet 0.1.0.

You pick one of five friends (Leo, Rin, Kai, Roxy or Mia), each with their own manner and voice, and a problem. Your
friend helps and you write. When you are stuck they notice and help more, up to the very line that goes wrong,
and step back as you get going. Code decides what is right: your tests
pass or they don't, and what you predict is checked against what your program really does.

## Five steps for every problem

1. **Understand.** Before any code, you work one test out by hand: what should `digit_sum(987654321)` give, and
   how did you get it? Your answer is checked against the test. After two wrong tries your friend tells you.
2. **Plan.** You say how you would solve it in plain words, then press **Act it out, Mia** (with your friend's name).
   Your friend does exactly what you said, word for word, and runs it on the tests. A step you left out is missing; a
   value you never set is never set. The page shows the values your words produced next to the right ones, where they
   part, and which of your words made it go wrong, underlined in your plan. When every test passes, Write opens. While
   you stay stuck your friend gives a little more: they point at the sentence, work the input by hand with you, teach
   the missing idea on another case with a worked example of the same kind, and last say one plan that works, for you
   to say your own way.
3. **Write.** You start from the first line, such as `def digit_sum(n):`, and write the rest. **Run the tests**
   marks each test ✓ or ✗ by running your code, and one large line at the top says how they stand, such as
   "✗ 2 of 4 tests fail" or "✓ All 4 tests pass". There is no hint button: your friend steps in by themselves
   when you are stuck, that is after two runs in a row with no new test passing, after 75 seconds without typing
   while tests fail, or when you tell them, such as "I'm stuck". While you stay stuck each step gives a little
   more; a new test passing takes one step back:
   - a start: what the first failing test needs, what your code gives, and the first thing to write for it. When your plan works but your code does not, you guess instead: "With
     digit_sum(472), what's n the first time it changes?" Then you see your code makes it 47.2 where your plan
     needs 47;
   - the one tool you need next, by name: what it is for, what it does on a tiny case, such as "47 % 10 gives 7", and
     which part of your program to write with it;
   - once, a puzzle: your plan in Python, its lines shuffled, with some parts blanked out (a Faded Parsons
     problem), to put in order;
   - last, your plan in Python to read next to your sentences and type your way. Then the problem counts only
     after you explain it and solve a practice problem of the same kind on your own.

   When a line of yours goes wrong and you ask for help, at any of these steps, you first hear which line it is, what it
   really does with the test, and what the test needs there. Finding the repair is yours. Ask again and your friend says it
   plainly, such as "this needs += so count adds 1 each time", and you type it.

   Beside the editor, each sentence of your plan shows the lines of your code that do it, or "not in your code
   yet". Point at a sentence to light its lines.

   Every problem you pass brings three practice problems of the same kind: the first right away, the others two
   and seven days later. When one is due it is the big message on the Problems page, and the end of the problem
   offers it as the next thing to do.

   You can also type to your friend. They answer what you asked first: "a loop or recursion?" gets one of the two, and
   why. "Is this right?" gets what the tests show. Asking for the code while a test fails makes your friend step in with
   more help.
4. **Trace.** When every test passes, **Trace it step by step** runs your own code on one test and draws it the
   way Python Tutor does: function calls on the left, lists and dictionaries on the right, arrows between them.
   Each variable keeps one colour, a value that just changed flashes, and each variable shows the values it has
   had so far, such as `total 0 → 3 → 5`. Your friend stops a few times to ask what comes next: what a variable
   will be after a line, what a function will return, or what happens on the line that fails. A short program
   with none of these, such as two lines that read a name and greet it, gets one question instead: what its last
   printing line will print, checked letter for letter, spaces included. You answer, then
   see the real value with a ✓ or ✗. Your first answer at each stop is the one that counts; trace the same code
   again and your answers are kept, change the code and you are asked afresh.

   ![The Trace step: your code, the frames and objects, and the friend's question](img/trace.webp)
5. **Explain.** **Tell Mia why it works** (with your friend's name) opens a conversation about your code, with your
   code beside it. You already said what it does in your plan, so here you say why: why each part is there, what would
   break without it, what happens on an input like 0 or an empty list. The lines your friend asks about light up, and
   so do the lines you name while you type or talk. The thoughts above their head fill in as you explain each part:
   teal means they got it, amber still fuzzy, red doesn't add up, a faint dot not heard yet, with a count such as "Mia
   gets 2 of 4 points". Some questions come with an input to try, such as an empty list: you say what you expect, then
   the input runs on your code and the result shows beside it. When you say you are stuck, ask for the answer twice,
   or a part gets nowhere after two questions, your friend steps in with more on that part, a little more each time: a
   more concrete question, the part of the code it is in, the idea taught on a different example, and last their notes
   read out.

   ![The Explain step: your code, the conversation, and the friend's thoughts](img/explain.webp)

When you press **I'm done**, the last page shows:
- one sentence on how it went, and the line to look at again;
- your code, with each part's margin coloured by how well you explained it;
- your tests, and every prediction next to what the code really did;
- your own words for each part you explained, and review cards for the rest.

Your friend reacts as you go: a cheer when every test passes or a prediction is right, a surprised "oh" when it
is wrong.

## How your friend helps you write it yourself

Every line your friend writes while you code has the same parts: an answer to what you asked, one idea, and one small
thing to do now. Each is checked before it is said (the puzzle is the one place you see lines of a solution, shuffled
and with parts blanked, and only after the steps before it):

1. Code refuses a line that holds a line of the solution you have not written, a whole piece of a program, or too many
   words.
2. A second, separate model call reads the line next to the solution and says whether it writes your program for you:
   code to copy, a line of yours read out word by word, or the whole solution. Naming a tool or a step, pointing at the
   line that goes wrong, and following it with the test's values are help and pass. How to repair that line passes only
   when you ask again after hearing which one it is.
3. A refused line is written again. After three tries your friend says a line made by code: what the first failing test
   needs, what you get, and one thing to do about it.

Measured on 201 attempts: twelve problems and fourteen messages ("just give me the code", "I still don't get it", code
that is one slip from right), apart from the ones the prompts were tuned on. It was on 23 December 2026, with
`claude-sonnet-5-6` as the friend; `claude-opus-5-6` read each line three times:

| | You know what to do next, and your question is answered | It wrote code for you |
|---|---|---|
| The prompt alone | 199 of 201 | 0 of 201 |
| With the checks | 193 of 201 | 0 of 201 |

The prompt alone did as well here, so this test does not show what the checks add. All five friends were also tried on five
newer problems: 70 of 70 and 0 of 70.

The first answer about a mistake was tried apart, on 18 kinds of mistake the prompts had not seen. It pointed at the line, said
only true things and left the repair to you 88 of 90 times, and gave the repair away in 0 of 90 first answers. When you asked
again, the repair came 90 of 90 times.

This is the author's own measurement; [testing.md](testing.md#the-help-test) says how it was made, how sure it is and
what it leaves out.

## Why it works this way

The research is about these ways of learning. Whether Ducklet itself makes people learn more has not been studied.

- **Explaining your own work makes you learn it.** Students who explain worked examples to themselves learn
  more from them ([Chi and others, 1989](https://doi.org/10.1207/s15516709cog1302_1)). Programmers find bugs the same way, by explaining code line by line to a rubber duck ([Hunt and
  Thomas, *The Pragmatic Programmer*](https://pragprog.com/titles/tpp20/the-pragmatic-programmer-20th-anniversary-edition/), first in 1999).
- **You produce the answer, so it sticks.** What you generate yourself is remembered better than what you read
  ([Slamecka and Graf, 1978](https://doi.org/10.1037/0278-7393.4.6.592)). So your friend asks first, and when they teach, they teach
  on another example and leave it to you to use the idea in your own code.
- **Help that fits how stuck you are.** A tutor gives more support while the learner is stuck and takes it away as
  they succeed ([Wood, Bruner and Ross, 1976](https://doi.org/10.1111/j.1469-7610.1976.tb00381.x)). Questions alone cannot
  supply an idea you have never met; a worked example can ([Sweller and Cooper, 1985](https://doi.org/10.1207/s1532690xci0201_3)).
- **Write, trace, explain.** Novices who can trace code can explain it, and those who can explain it can write
  it ([Lopez, Whalley, Robbins and Lister, 2008](https://doi.org/10.1145/1404520.1404531)). Predicting what code does before running it is the first step of PRIMM ([Sentance,
  Waite and Kallia, 2019](https://doi.org/10.1080/08993408.2019.1608781)).
- **Seeing memory.** The trace follows Python Tutor's picture of frames and objects ([Guo, 2013](https://doi.org/10.1145/2445196.2445368)).
- **Puzzles before answers.** Faded Parsons problems teach programming patterns while still making you write
  part of the code ([Weinman, Fox and Hearst, 2021](https://doi.org/10.1145/3411764.3445228)).

PolyForm Strict 1.0.0 licence.
