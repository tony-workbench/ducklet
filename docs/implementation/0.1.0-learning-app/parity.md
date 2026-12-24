# The page compared with the design guide

Version 1.0, 21 December 2026. Compared: the style sheets and scripts in `src/ducklet/ui/`, the pictures in
`tests/ui/baseline/` (17 screens at 1280 and 390 px), and [the guide](../../design/README.md).

| What | Result |
|---|---|
| Tokens | every token the guide names is in `tokens.css`; every token used is declared |
| Components | every class and file the guide names exists |
| Dark pages | all 17 screens |
| Friend in a lit card | on every screen that shows the friend; Add your own code, Settings, Skill map and Results have none |
| One main button | one filled yellow button in sight on every screen |
| Contrast, touch size, sideways scrolling | measured by `check_ui.py --only look`, passed |

Two places where the page and [screens.md](../../design/screens.md) are not quite the same. Neither stops anybody:

| Screen | The guide | The page |
|---|---|---|
| Explain on a phone | the friend's line is seen first | the code and the points stand above it; with many points the line is near the lower edge |
| Settings | the friend is seen first | the word "Settings" is larger than the friends under it |
