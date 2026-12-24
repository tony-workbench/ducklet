# Ducklet: sound on the page

Version 1.0, updated 21 December 2026, for Ducklet 0.1.0. What the page plays and hears besides the friend's voice.
The voice services are in [design.md, section 10](design.md#10-optional-services); how a spoken turn is measured is in
[section 5](design.md#5-after-the-session). Read this and section 7 before changing `ui/friend*.js`, `ui/reactions.js`,
`ui/sounds.js` or `ui/replay.js`.

## Sounds

(`ui/sounds.js`) The page plays its sounds with Web Audio. Each one comes from its file in
`ui/assets/sounds/` when the file is there and decodes; otherwise the page makes it itself, as below.

| Sound | When | File | Made by the page |
|---|---|---|---|
| chime | a point becomes clear | `chime.mp3` | two sine notes (880 and 1320 Hz) that ring out in half a second |
| end phrase | the session is over | `end.mp3` | three rising notes (C, E, G), about 1.2 s |
| room tone | while the session is open, in the mode "Cues + room" | `room.mp3`, on a loop | looped white noise through two low-pass filters (420 and 900 Hz) |

- **The files** are made with ElevenLabs Sound Effects by `scripts/make_sounds.py` from short prompts kept in
  the script: a soft two-note marimba chime of 0.8 s, a gentle three-note rising phrase of 1.8 s, and 20 s of
  quiet study-room ambience asked for as a seamless loop (model `eleven_text_to_sound_v3`, MP3 at 44.1 kHz).
  The script also writes `sounds.json`, the list of the files that are there; the page asks only for the files
  on that list, so a missing file costs no request. After the first press the page fetches the list and the
  files once, decodes them with its one audio context and keeps them. A file that is missing, does not decode
  or holds only silence is left out and the page's own sound plays in its place; so does a cue asked for
  before its file has decoded. A room tone that began from noise switches to its file when the file arrives.
  The silence an MP3 file carries at its start and end is cut off, so a cue starts at once and the room loop
  has no gap.

- **The setting** is "Sounds: Off / Cues / Cues + room" on the Settings screen, "Cues" at first. The browser
  keeps it (`localStorage`, `ducklet.sounds`). Pressing a choice plays the chime.
- **Nothing before a press.** The audio context is made for the first sound after the learner has pressed
  or typed; before that every cue does nothing. All of these sounds share that one context.
- **The friend's voice comes first.** `friend.js` tells `sounds.js` when a voice starts and ends. While one
  plays, a chime is skipped, a cue that is ringing fades out, the room tone drops to a quarter, and an end
  phrase waits for the end of the line. At the end of a session the phrase comes after the spoken recap.
  On the summary one sound plays at a time: a recording played back stops the friend's voice, and the recap
  or a card read out stops the recording. Two cues never ring over each other; the end phrase takes the place
  of a chime that comes with it.
- **Levels**: a note peaks at 0.05 of full scale; the room tone is noise at 0.05 before the filters, which
  leave a low hum. A file is played as loud as the sound it stands for: a cue file is scaled so its loudest
  sample matches the peak the page's notes reach together (0.068 for the chime, 0.058 for the end phrase), and
  the room file so its RMS matches that of the filtered noise (0.105 per unit of the room level, so about
  0.005 at 0.05). The room level, its drop under the voice and every rule above are the same for files. The room tone stops when the tab is hidden, when the session is over and when the screen
  is left.

## Listening reactions

(`ui/reactions.js`) While the learner holds the talk button, the friend reacts to a
pause: the `listen` clip (a blink and a tilt of the head), the mark beside them, and, with a voice service, a
tiny sound.

- **The moment** comes from the loudness readings `delivery.js` already takes, 20 a second. `hearLevel(state,
  level, ms)` takes one reading and says whether to react now; `reactionTimes(levels, frameMs)` runs it over
  a whole row and is a pure function. The friend reacts when the learner has spoken for 1.2 s since the last
  pause and has then been silent for 550 ms, at most once in 6 s and once per pause, and not once a silence
  has lasted 1.5 s. Silence is anything under 15% of the loud level so far; a sound shorter than 100 ms is a click.
- **Never over the friend.** No reaction while either friend's voice plays.
- **The sound**: on the first hold the page asks `/speak` for "Mm.", "Mm-hm." and "Oh?" in the friend's
  voice, once per friend, and keeps the three clips in memory; a reaction plays one of them at 0.3 of full
  volume. Without a voice service, or with the voice turned off, the reaction is the clip and the mark only.
- **The setting** is "Listening reactions" on the Settings screen, on at first, kept by the browser
  (`ducklet.reactions`).

## The speaking mark

(`ui/reactions.js`, `voiceMark`) Four small bars beside the friend's face are shown
while the friend's voice plays. `friend.js` reads the loudness of the playing audio through an analyser on
every frame and hands it to the mark, which sets the height of its bars from it; a listening reaction shows
the same mark for a moment with one rise of the bars. The mark is a sibling of the friend's box and never a
parent of it: a parent with a transform, an animation, a filter or an opacity is a layer of its own, and the
friend's white ground would show in it as a white box. With reduced motion the mark is shown still and a
reaction plays no clip.

## Hear it back

(`ui/replay.js`, `delivery.turns`) The summary lists the learner's turns as sentences. In a spoken turn every sentence is a button that plays the
learner's own recording.

- **Where the recording is.** The page keeps the recording of each hold of the talk button in its own memory,
  with the words and the word times the speech service returned for it, for the session in progress only (at
  most 60 holds). It is never written to disk, by the page or by the server, and it is sent nowhere new: the
  one place a recording goes is the speech service that writes down its words. Closing or reloading
  the tab drops it; the summary then shows the same sentences as text. A typed turn has no recording and no
  play control.
- **With word times** (`alignSentences`): the text of a hold is cut at `.`, `!`, `?` and `…`, and the words are
  dealt to the sentences in order, one word time per written word (by share when the two counts differ). A
  sentence plays from 0.12 s before its first word to the end of the turn, and the sentence being said is
  lit. The longest silence inside a sentence or right before it is its pause; when that reaches the bar of
  `delivery.own_usual` (2 s, or twice the learner's median pause) the sentence is underlined and carries the
  pause's length.
- **Without word times** (Gemini): the page knows which hold a sentence was said in and nothing finer. Any of
  its sentences plays that hold from its start, then the holds after it, and the turn's strip shows where the
  pauses were.
- **Edited words.** When the message that was sent is not the holds' text, the turn plays as a whole.
- **The turn's verdict.** `mastery.turns` (from `delivery.turns`) has, for every spoken turn, `{turn, verdict,
  reason, speaking_ms, pauses, long_pause_ms}`: the same verdict as above, here for the turn and not for a
  point. A hesitant turn has a dashed amber edge.

Playback decodes the recording with Web Audio, so it starts at the exact time in any format the browser
recorded.
