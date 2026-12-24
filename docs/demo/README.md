# Ducklet: recorded demo

Version 1.0, updated 23 December 2026, for Ducklet 0.1.0.

A static copy of the Ducklet page that replays real sessions. It needs no server and no API key, and it sends
nothing anywhere.

- It opens with the point: working code, one question about it, and a friend who gets the answer. This plays once, in
  about six seconds, and waits.
- It has one problem, Digit sum, with each of the five friends: Leo, Rin, Kai, Roxy and Mia. Pick a friend (they
  say hello in their own voice), then press the button with the yellow ring at each step. In Write the friend first points
  at the wrong line, and tells the repair when asked again. Every line a friend says is played in their ElevenLabs voice,
  and Claude Sonnet 5.6 found the words. The learner's words are filled in for you; they are much the same with every friend, so
  you can hear how each one answers.
- Results shows the help test. Cards holds a question for each part that took more than one try, once the session has
  ended; with most friends there is none.
- The other problems, the microphone and the settings work in the real app.

What is in the folder:

- `data.json` is the index: the problem, its title, and the recording of each friend.
- `recordings/<friend>.json` is one session in order: each step the learner took (text typed into a box, a
  button pressed) and each answer the app gave.
- `audio/<friend>/` holds the friend's lines in their ElevenLabs voice, with their fixed lines too (a murmur,
  "Hmm, let me think.", a "got it" opener), since whether one comes up depends on timing. Every sentence of an answer is
  there, also one the recorded learner did not wait for.
- `results.json` is the help test the Results screen shows, copied from `results/claude/leak-report.json`.
- `version.json` names the version and the code of the page copy, so the live page can be compared with it.
- Everything else is copied from `src/ducklet/ui/`, so the demo runs the app's own page code (`demo.js`
  answers the page from the recordings).

After a change of the page, only the copy is renewed:

```bash
python scripts/export_demo_site.py             # copies the page and writes version.json
python scripts/export_demo_site.py --check     # is the copy current?
python tests/ui/check_demo.py                  # plays every friend's session headless; fails on any unvoiced line
```

**The recordings and voices are made again only when the owner says so**; it costs money and changes what people hear.
It needs an ElevenLabs key and the five friends'
designed voices (`scripts/design_voices.py` writes them to `.ducklet/elevenlabs_voices.json`), a key for the friends' words
(`--claude` with an Anthropic key, a Gemini key, or another OpenAI-compatible service), Playwright with Chromium, and
ffmpeg. The same service writes what the learner answers in Explain, since the friend's questions are new each time:

```bash
python scripts/record_demo.py --all --claude             # the five friends
python scripts/record_demo.py --friend leo --claude      # one friend again
python scripts/record_demo.py --fill                     # voice any line the recordings lack, without recording again
```

Serve the folder with any static file server. It goes online with a push to `main`; keeping a copy before, checking the live
page after, and going back are in [RELEASE.md](../../RELEASE.md).
