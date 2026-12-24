# Demo video: script

Version 2.0, updated 23 December 2026. File: [ducklet-demo.mp4](../ducklet-demo.mp4), 166 seconds, 1920 x 1080, 30 pictures a
second, 8 MB, English voices, captions on a bar under the picture. It shows version 0.1.0 with Digit sum and Mia, and
nothing that is only in design.

## The need

A program that passes its tests can still be a mystery to whoever handed it in. The video shows one learner whose plan and
code go wrong at the same place, what the friend does about it, and the learner saying in the end why the program works.

## The script

In *italics*: the narrator, a stock voice that is none of the friends. Everything else is said by the friends themselves.

| Time | On the screen | What is said |
|---|---|---|
| 0:00 | The first screen of the demo: working code, a question about it, an answer | *This code works. But can you say why?* |
| 0:05 | The five friends; Mia says hello | *Ducklet gives you a friend who helps, and leaves the writing to you.* |
| 0:15 | One test worked out by hand: 45 | Mia asks what it gives and how you worked it out |
| 0:27 | The plan acted out: 524.44 instead of 13, the wrong words marked; then the plan is changed | *Then say your plan, and your friend does exactly what you said.* Mia tells what she did and asks which sentence should change |
| 0:46 | The program is typed with `/`; tests fail | *Now you write it.* Mia: guess what `n` is |
| 0:57 | 47.2, not 47. "Which line makes the decimals?", then "How do I repair it?"; `//` goes in and all tests pass | *Stuck? Your friend shows you where to look.* Mia names line 5 and what it does, and tells the repair only when asked again |
| 1:41 | The program runs step by step; a wrong guess, then what really happened | *Next, watch it run, and guess what comes.* |
| 1:55 | Two answers; the points fill up; "6 of 6 points" | Mia asks why each part is there, then where the line that returns the total belongs |
| 2:21 | A practice problem with the same idea, and the Results screen | *Days later, the same idea comes back in a new problem.* |
| 2:27 | A program of your own is typed in | *Bring your own code, too.* |
| 2:31 | The microphone button is held, the words appear | *And hold the button to just say it.* |
| 2:35 | 201 dots, all of them green | *And does the friend hold back? In our test, every time.* |
| 2:40 | The friend, the address of the demo and of the code | *Come and explain something to a friend.* |

From Understand to Explain it is the recorded session of the [demo](../demo/README.md). A few of its steps are left out: the
second run of the plan, two runs of the tests that fail, the rest of the trace, and the answers between the first and the last
question of Explain. No line of a friend is cut: the bubble, the voice and the caption say the same words. The scenes after it are the
app itself without a model, with the practice problems already solved and the words for the microphone given.

## How it is made

```bash
python scripts/make_demo_video.py                  # the whole film, about half an hour
python scripts/make_demo_video.py --rehearse DIR   # its times, captions and one picture a second
python scripts/make_demo_video.py --narrate        # after a change of the narrator's lines or the recordings
```

The scenes are in `scripts/make_demo_video.py`, the camera, captions and sound in `scripts/filmkit.py`. The page runs on the
film's clock and every picture is drawn before the next one starts, so a busy computer cannot make the film stutter.
[film/](film/) keeps the narrator's clips, the time of every word (the captions come from it) and `film.json`: what is
said and shown when. There is no music. The
file is kept under 9 MB, because GitHub plays a film on its page only under 10.

## Chapters

The file carries them, so a player can jump:

```text
0:00 Can you explain it?
0:15 Understand
0:27 Plan
0:46 Write
0:57 Help
1:41 Trace
1:55 Explain
2:21 Again, days later
2:27 Your own code
2:35 Does it hold back?
2:40 Try it
```

## Before a video goes out

1. The script above is changed first, then the scenes.
2. `ffprobe` shows the length, picture, sound and every chapter.
3. Two pictures a second are looked at one after the other: nothing covers anything, nothing stands still for long.
4. Speech to text over the finished sound says what the captions say; the voices are equally loud.
5. It plays from the first to the last second with sound, and shows nothing that is not in the version it names.
