# Tokens

All of them are custom properties in `src/ducklet/ui/tokens.css`. The other sheets use them by name. A value written
out elsewhere is a one-off, and its rule says why in an `ad-hoc:` note. `python scripts/checks/check_styles.py` finds
the ones that do not. Free of a note are 0, borders and outlines of 1 or 2 px, and the size of the whole window.

## Type

Figtree for everything to read, JetBrains Mono for code. Both are served by the app (`assets/fonts/`, Open Font
License) and swap in when they arrive. Letters in code are never joined: `//` stays two slashes.

| Token | Weight, size/line | For |
|---|---|---|
| `--h1` | 900 38/46 | the one message of a screen |
| `--h2` | 900 30/40 | the status line, a question that fills the screen |
| `--h3` | 900 24/32 | the friend's line in Explain |
| `--h4` | 600 20/28 | the head of a section |
| `--h5` | 700 16/24 | the head of a small group |
| `--body-lg`, `-medium` | 400, 500 18/23 | the line under a headline |
| `--body-md`, `-medium` | 400, 500 16/22 | text |
| `--body-sm`, `-medium` | 400 14/16, 500 14/24 | labels, notes |
| `--caption`, `-strong` | 500, 600 12/16 | the smallest words: badges, states |
| `--code-lg`, `-md`, `-sm`, `-xs` | 24/32, 16/24, 14/22, 12/16 | code, by where it stands |
| `--btn-font`, `--btn-sm-font` | 700 16/18, 500 12/14 | button labels |

On a screen up to 820 px wide, the headings step down one size and follow the width of the screen.

## Space

`--xxs` 4, `--xs` 8, `--sm` 12, `--md` 16, `--lg` 24, `--xl` 32, `--xxl` 48, `--section` 96.

## Sizes

| Token | Value | For |
|---|---|---|
| `--measure` | 64ch | the widest line of text to read |
| `--page`, `--page-wide` | 1120, 1480 | a screen; a screen with code beside the talk |
| `--face` | 80 | the friend's round portrait on a phone |
| `--stroke`, `--strip` | 1.5, 3 | the edge of a bubble or a mark; a coloured strip along a line |
| `--dot`, `--dot-lg` | 8, 10 | dots |
| `--glyph-sm`, `--glyph`, `--tick` | 12, 14, 18 | small drawn signs; a badge's icon; a tick or a step's number |
| `--tip-gap` | 10 | from a hint to what it points at |

## Corners

| Token | Value | For |
|---|---|---|
| `--r-xs` | 2 | the underline of a link, small marks |
| `--r-badge` | 4 | badges |
| `--r-sm` | 6 | small chips |
| `--r-md` | 8 | rows, frames, hints |
| `--r-lg` | 12 | code, boxes with several lines |
| `--r-bubble` | 16 | the friend's bubble |
| `--r-xl` | 30 | cards, the lit card of the friend |
| `--r-pill` | 50 | buttons |
| `--r-full` | 9999 | inputs, round buttons, portraits |

## Colour

| Tokens | For |
|---|---|
| `--hall`, `--hall-mid`, `--hall-floor`, `--hall-light` | the background, lit warm from the upper left and violet from below |
| `--surface`, `--surface-2`, `--surface-3` | code, boxes and cards; a box inside one; what is raised again |
| `--line`, `--edge` | a quiet line between things; the border of something you can press or type in (3 to 1 or more) |
| `--overlay` | the scrim behind a drawer: `#050505` at half strength |
| `--ink`, `--ink-2`, `--ink-3` | text, quieter text, the quietest text |
| `--on-light` | text on the accent |
| `--accent`, `--accent-active` | duck yellow, and under the pointer |
| `--focus` | the ring of the keyboard focus: white |
| `--good`, `--warn`, `--bad` with `-ink`, `-bg`, `-line` | clear, not quite, wrong: the mark, its text, its ground, its border |
| `--lit`, `--lit-line` | the line of code that is meant |
| `--tok-kw`, `--tok-str`, `--tok-num`, `--tok-fn` | code colours |
| `--name-0` to `--name-7` | the names of variables in a trace: one name keeps one colour through the run |
| `--spot-a`, `--spot-b`, `--spot-c`, `--spot-rim`, `--friend-line` | the light on one friend and the edge of their bubble (`friend.css`) |

## Controls

| Tokens | Value |
|---|---|
| `--btn-lg-*` | 50 high, padding 16/24, gap 8 |
| `--btn-md-*` | 40 high, padding 8/16 (secondary 10/22), gap 8 |
| `--btn-sm-*` | 30 high, padding 8, gap 4 |
| `--btn-circle-lg`, `-md`, `-sm` | 54, 40, 30 |
| `--btn-disabled` | 48% |
| `--input-h`, `--input-pad` | 36 high (44 for a finger), 16 at the sides |
| `--mouse`, `--touch` | 32 and 44, the least a mouse and a finger need |
| `--press` | the one of the two that fits the pointer |

## Motion

`--quick` 0.15 s for a change under the pointer, `--ease` 0.25 s for something that comes in, `--stagger` 90 ms from
one item to the next. With reduced motion nothing moves by itself: no clips, no hops, no rings.
