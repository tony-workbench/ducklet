# Ducklet: recorded demo

A static copy of the Ducklet page that replays real sessions. It needs no server and no API key, and it sends
nothing anywhere.

- It has one problem, Digit sum, with each of the five friends: Leo, Rin, Kai, Roxy and Mia. Pick a friend (they
  say hello in their own voice), then press the button with the yellow ring at each step. Every line a friend
  says is played in their ElevenLabs voice. The learner's words are filled in for you; they are much
  the same with every friend, so you can hear how each one answers.
- Cards shows the cards the session made once it has ended, and Results shows the leak test.
- The other problems, the microphone and the settings work in the real app.

What is in the folder:

- `data.json` is the index: the problem, its title, and the recording of each friend.
- `recordings/<friend>.json` is one session in order: each step the learner took (text typed into a box, a
  button pressed) and each answer the app gave.
- `audio/<friend>/` holds the friend's lines in their ElevenLabs voice, with their fixed lines too (a murmur,
  "Hmm, let me think.", a "got it" opener), since whether one comes up depends on timing.
- `results.json` is the leak test the Results screen shows, copied from `results/leak-report.json`.
- Everything else is copied from `src/ducklet/ui/`, so the demo runs the app's own page code (`demo.js`
  answers the page from the recordings).

To rebuild it, record the sessions, then copy the page. Recording needs an ElevenLabs key and the five friends'
designed voices (`scripts/design_voices.py` writes them to `.ducklet/elevenlabs_voices.json`), a Gemini key or
another OpenAI-compatible service for the friends' words, Playwright with Chromium, and ffmpeg:

```bash
python scripts/record_demo.py --all            # the five friends
python scripts/record_demo.py --friend leo     # one friend again
python scripts/record_demo.py --all --ai-url http://127.0.0.1:8089/v1 --ai-model google/gemini-4-hydrogen
python scripts/record_demo.py --fill           # voice any line the recordings lack, without recording again
python scripts/export_demo_site.py
python tests/ui/check_demo.py                  # plays every friend's session headless; fails on any unvoiced line
```

Serve the folder with any static file server.
