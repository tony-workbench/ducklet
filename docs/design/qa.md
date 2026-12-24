# Checking a changed screen

`tests/ui/check_ui.py` walks through every key screen in a headless browser and looks at each one:

- no sideways scrolling at 320, 360, 375, 390, 426, 440, 768, 900, 1280 and 1440 px;
- contrast of 4.5 to 1 (3 to 1 for large type), measured on the pixels behind the letters;
- 44 px for a finger on the phone, 32 px for a mouse;
- no part of the screen over another one, and every style sheet the screen needs loaded;
- the picture at 390 and 1280 px against its baseline in `tests/ui/baseline/`. Pictures at 375 and 426 px are kept in
  the `--out` folder to look at.

`--only room` opens every step at 1280 x 800, 1280 x 720, 1440 x 900, 390 x 844 and 375 x 667 with the longest line the friend
may say and a card of help open. The box and its button must be whole in the window, unscrolled, with nothing over them.

`--only arrival` also adds up what the first screen fetches, compressed, and fails over 80 KB.

```sh
python tests/ui/check_ui.py --only look --out shots
```

## When a picture differs

The check names the screen and how much of it changed. Put `shots/<size>-<screen>.webp` next to the file of the same
name in `tests/ui/baseline/` and look at both.

- **You did not mean it:** fix the page.
- **You meant it:** renew the pictures and say in the pull request which screens changed and why. Add a line to the
  changelog of the [guide](README.md).

```sh
python tests/ui/check_ui.py --only look --update-baseline
```

A picture counts as changed when more than 2% of its 16 px blocks differ clearly. The smoothing of letters differs
from one system to another and stays under that.

## Which motion the checks cover

| Check | Motion |
|---|---|
| `tour`, `failures`, `help`, `voice`, `sounds`, `arrival`, `slow` | normal |
| `calm`, `room`, `look` (the baseline pictures) | reduced |
| `tests/ui/check_demo.py` | normal |

## Look for yourself

Before a pull request with a changed screen, open its picture at both sizes and ask:

1. What do I see first? Is it the one thing this screen is for?
2. Is anything said twice?
3. Is every value a token? Does every raw one say why it is there?
4. Do hover, focus, disabled, busy, empty and failed all look meant?
