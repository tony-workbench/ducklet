# Prompts for pictures, clips, voices and sounds

Version 1.0, updated 21 December 2026, for Ducklet 0.1.0. The final prompts behind the media the app ships. Drafts are not
kept here. A new picture, clip, voice or sound adds its final prompt to this page in the same change.

| Media | Prompts |
|---|---|
| Voices of the five friends | in the code that makes them: `SOUND` in `scripts/design_voices.py`; `--dry-run` prints them |
| Narrator of the demo video | the lines are `LINES` in `scripts/filmkit.py`; a stock voice of ElevenLabs with its usual settings |
| Chime, end phrase, room tone | in `scripts/make_sounds.py`; `--dry-run` prints them |
| Roxy's face in each mood | below |
| Pictures of Leo, Rin, Kai and Mia; how the five figures were first drawn; the clips | made before this archive began, and their final prompts were not kept. The next one made is entered here |

## Roxy: closed-mouth listening picture

The picture every other one starts from. An edit with Gemini's image model of the drawing of her figure.

```text
Edit this image. Keep everything exactly as it is, pixel for pixel: the same framing, the same body position,
the same head position, the same hair, the same clothes, the same hands, the same phone, the same tattoo, the
same lines, colours and white background. Do not move, zoom, crop or redraw anything else. Change only the
mouth: remove the bubble gum bubble completely and draw her mouth closed in a lazy, slightly amused one-sided
smirk, lips together, no teeth. The eyes stay half-lidded, relaxed and looking at the viewer.
```

## Roxy: the other expressions

Each is an edit of the listening picture with Gemini's image model, so that only the face changes. The shared text:

```text
Edit this image. Keep everything exactly as it is, pixel for pixel: the same framing, the same body position,
the same head position and tilt, the same hair, the same clothes, the same hands, the same phone, the same
tattoo, the same lines, colours and white background. Do not move, zoom, crop or redraw anything else. Change
only the facial expression (eyes, eyebrows and mouth): <the expression>
```

The expression, by the name of its file in `assets/roxy/`:

- `curious`: curious and interested in a laid-back way: one eyebrow raised, eyes opened wider than her usual half-lidded look and bright with interest, mouth slightly open in a small 'oh', as if saying 'huh, go on'.
- `confused`: confused and a little lost: eyebrows drawn together and slightly raised in the middle, eyes a bit narrowed and questioning, mouth slightly open in a small uncertain shape, as if saying 'wait, I don't follow'.
- `gotit`: delighted because it suddenly makes sense: a big bright open grin showing joy, eyes shining and slightly curved with happiness, eyebrows lifted.
- `thinking`: she is quietly thinking something over. Both eyes look up and away towards the upper corner, not at the viewer; one eyebrow is slightly higher than the other; the mouth is closed in a small calm, slightly pursed neutral line with no smile and no puffed cheeks. A calm pondering look, clearly different from a smile.
- `holdback`: holding back from blurting something out: lips pressed tightly shut in a wobbly line with slightly puffed cheeks, eyes glancing sideways away from the viewer, eyebrows raised a little.
- `forgot`: (plus one small sweat drop near the temple) sheepish because of forgetting something: an awkward apologetic smile, eyebrows tilted up in the middle, eyes half closed in embarrassment.
- `sorry`: apologetic and a bit worried: eyebrows slanted up in the middle, eyes soft and concerned, a small closed frown.
- `blink`: exactly the same lazy closed-mouth smirk as now, but with both eyes gently closed, as in the middle of a blink; closed eyelids drawn as soft curved lines with lashes.
- `talk`: exactly the same relaxed half-lidded eyes and eyebrows as now, but the mouth is open mid-sentence in a natural medium-open speaking shape.
