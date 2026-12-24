# Components

Open [examples.html](examples.html) next to this page: it shows each of these in every state. The parts themselves
are made in `src/ducklet/ui/parts.js` unless a row names another file.

## Buttons (`button.css`)

`btn-{shape}-{size}-{kind}`: shape `pill` or `circular`, size `large`, `medium` or `small`, kind `primary`,
`secondary` or `text`. `.btn` is a medium primary pill.

| Kind | Look | For |
|---|---|---|
| primary | accent ground, no border | the one next step; at most one in sight |
| secondary | surface ground, 1 px border | another way to go on |
| text | no ground | stepping back: Cancel, Skip |

- Under the pointer a primary button darkens a little; a secondary one turns its border and label to the accent.
- Disabled: 48%, a "not allowed" pointer, no change under the pointer.
- A button at work says so ("Sending", "Saving…") and says when it is done. Looking busy and being disabled are two
  separate things.
- The area around a small button takes the press too: up to 32 px for a mouse, 44 for a finger. The button keeps its
  size.
- Pressed while the friend is still busy, it says "Next in line…" and does its work right after.

Links inside text use `.link`: underlined, accent under the pointer.

## Boxes to type in (`input.css`)

- One line: a full pill, 36 px high, 44 for a finger. Several lines: 12 px corners.
- The border is always clearly visible. Under the pointer it is lighter; with the focus it is white, with no ring.
- Disabled: the whole box at 50%.
- The example text is a possible answer and ends with "…". It never starts with "For example".
- A text over its limit is not cut: a line under the box says how much is too long.

## Choices (`input.css`)

`.seg` is a row where one is chosen, `.choice` a friend in Settings, `.check` a tick. What is chosen is marked by
`aria-pressed="true"` or `checked`, and the style follows that attribute.

## The friend (`friend.css`, `friend.js`)

- A picture or a clip on the friend's own lit card, never straight on the dark page. On a phone it is a round
  portrait.
- Each friend has their own light; nothing else on the page changes colour with them.
- Clips play one after another on top of the picture. With reduced motion there are none.
- The mark beside the friend moves with their voice. It stands outside the picture.

## The friend's bubble (`friend.css`)

- Surface ground, a 1 px edge in the friend's colour, 16 px corners with a square one at the bottom left.
- It holds only what the friend says. Line breaks stay, long words wrap. The flag "Too much" and notes stand under it.
- What the learner answers goes in the box below. The box is never closed: a message sent while the friend is still
  thinking goes out right after their line.

## Thinking dots (`friend.css`)

Three dots of 8 px, 4 px apart, in one colour. Each hops 3 px, 250 ms up and 250 ms down, 100 ms after the one
before it; then all rest for 200 ms. One round is 900 ms. They show only while something is running, leave as soon as
there are words, and are a `role="status"` with the label "<friend> is thinking". With reduced motion they stand still.

## Thoughts (`session.css`)

One bubble for each point the friend should get.

| State | Look | Words |
|---|---|---|
| not heard yet | an empty ring | none: the name would give it away |
| clear | green, solid edge | the point's name, "✓ got it" |
| fuzzy | amber, dashed edge | the learner's own words, "still fuzzy" |
| wrong | red, solid edge | the learner's own words, "doesn't add up" |

The one being asked about has a yellow ring. A press opens a note under it.

## Badge (`base.css`)

`.badge`: a 14 px icon and a 12/16 label, 8 px apart and 8 px from the sides, 4 px corners. `data-kind="done"` is green
with a tick, `owed` is amber with a clock.

## Hint (`base.css`)

`withTip(element, text, side)`. It shows on hover and on keyboard focus, Escape puts it away, and it points at its
element from any of eight sides. A hint never holds something the learner needs. A value that is cut short takes the
focus, and its hint shows it whole; the browser's own `title` is not used, since a finger and a keyboard cannot reach it.

## Notes and errors (`base.css`)

`.error` is one line in red ink with `role="alert"`: what happened, and a "Try again" button when trying again helps.
`.note` is a quiet line with `role="status"`.

## Boxes that scroll (`base.css`, `dom.js`)

Every box that scrolls inside a screen goes through `showsMore(element)`: code, the earlier messages, a help card, the
table of guesses, the strip of steps. It fades each side where there is more to see: left, right or bottom. All five steps
fit on a phone from 390 px; on a narrower one the strip of steps scrolls to the current step.
