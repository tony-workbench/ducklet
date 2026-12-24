# Design guide

Version 1.0, 21 December 2026. It covers the browser page in `src/ducklet/ui/` and the recorded demo, which runs the
same files.

| Page | What it answers |
|---|---|
| [tokens.md](tokens.md) | Which colours, type sizes, spaces, corners and timings there are |
| [components.md](components.md) | What each shared piece looks like, its states, its class and its style sheet |
| [screens.md](screens.md) | What each screen puts first, and how it is laid out |
| [examples.html](examples.html) | Every component in every state, drawn with the real style sheets |
| [qa.md](qa.md) | How to check a changed screen against its baseline picture |

These pages are the authority. If a drawing or an old screenshot says something else, they win; if the style sheets
say something else, one of the two is a bug.

## The rules behind it

- **One message per screen.** The largest type holds the one thing to see first. The rest is smaller and quieter,
  and nothing is said twice.
- **Show it.** A drawing, a colour or a short motion before a sentence.
- **Every page is dark.** The friend is the only thing in the light: they always stand in their own lit card.
- **One accent.** Duck yellow is for the main button, what is chosen, the current step, and a link under the
  pointer. Green, amber and red only say how something stands.
- **Flat.** No drop shadows. A line or a lighter surface sets things apart, and a scrim sets a drawer apart. The
  light behind the friend is part of the picture.
- **Words carry the meaning.** A state has a word or a mark as well as its colour.

## Changing it

1. Look for a token first, then for a component. A value used twice becomes a token. A value that stays raw carries
   an `ad-hoc:` comment that says why.
2. Change the style sheet, the page here that describes it, and `examples.html` together.
3. Run the page checks. When the pictures changed on purpose, renew the baseline ([qa.md](qa.md)).
4. Add a line to the changelog: what changed, where it applies and why.

## Changelog

Newest first.

### 1.0 (21 December 2026)

**Added**

- "Try again" on every step of a problem that failed, and "Next in line…" on a button pressed while the friend is busy.
- A fade on code, earlier messages and the table of guesses where there is more to see.
- Tokens for the sizes that come back: the measure of a line, dots, strokes, small signs, the area a press needs.
- `scripts/checks/check_styles.py`: a value without a token has a note that says why.
- `tokens.css`: type, space, corners, buttons, inputs, overlay and motion as custom properties.
- Buttons named `btn-{shape}-{size}-{kind}`. `.btn` stays as the short name of the medium primary button.
- One thinking indicator, badges, hints on hover and focus, and a fade where a box scrolls.
- Figtree and JetBrains Mono, served by the app itself.
- This guide, its examples and the baseline pictures.

**Changed**

- Plan, Write and Explain: the box and Send stay in the window with the longest line of the friend and a card of help open.
  On a phone, Write keeps them at the foot, as Explain does. Before, a long line pushed them out of sight.
- A line of text to read is up to 64 letters wide everywhere (it was 60, 62 or 70), so all screens share one measure.
- Badges have 8 px around the icon and at the sides, so the words stand clear of the edge.
- Small buttons take a press 32 px high with a mouse. They look the same.
- Values cut short in the plan's run and in the trace show whole in a hint that the keyboard and a finger reach.
- The first screen loads only its own style sheets and pictures at the size they are shown.
- Explain on a phone: the box and Send stay at the foot of the window.
- Problems: what is still to do comes before what is solved.
- The end of a problem: a card without a question of its own is one short line.
- Each screen has its own style sheet and loads its own code.
- Text boxes: a pill for one line, 12 px corners for several, a white border on focus.
- The friend's bubble: 16 px corners, square at the bottom left. Buttons stand under it.
- Results starts with the learner's own numbers. The test of the friend is one sentence with a link.

**Fixed**

- Faint text on the warm part of the background: every text now has a contrast of 4.5 to 1 or more.
- Touch targets under 44 px on tablets and phones.
- Dots that kept moving after a reply had failed.
- Arrows of the trace end at their dot, and each variable name has its colour.
- All five steps in sight on a phone; tests that break after a bracket or a comma, not inside a value.
- "Earlier messages": a centred cross, whole hints, and long code that scrolls in its own box.
