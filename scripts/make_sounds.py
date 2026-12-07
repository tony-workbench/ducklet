"""Makes the page's three cue sounds with ElevenLabs Sound Effects: one MP3 file per sound.

    python scripts/make_sounds.py --dry-run         # prints the prompts; needs no key and sends nothing
    python scripts/make_sounds.py                   # makes the sounds that are not there yet
    python scripts/make_sounds.py --only chime,end  # makes these again

The files go to `src/studyfriend/ui/assets/sounds/` as `chime.mp3`, `end.mp3` and `room.mp3`, next to
`sounds.json`, the list of the sounds that are there, which the page reads (see ui/sounds.js). A sound that is
missing, or a file that does not play, leaves the page's own synthesized sound in its place. The key is read
from the environment, `.env` or the Settings page, and is never printed.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from studyfriend.config import load_settings  # noqa: E402
from studyfriend.elevenlabs import ElevenLabs  # noqa: E402
from studyfriend.llm import ModelError  # noqa: E402
from studyfriend.partners import Partners  # noqa: E402

OUT = ROOT / "src" / "studyfriend" / "ui" / "assets" / "sounds"
# name: the prompt, its length in seconds, how closely the service follows the words (0 to 1), and whether it loops
SOUNDS = {
    "chime": ("A soft, warm two-note marimba chime, the second note higher, gentle wooden mallets, short natural "
              "decay, close and dry, no reverb tail, no other sounds.", 0.8, 0.6, False),
    "end": ("A short, gentle three-note rising phrase on a soft marimba, warm and calm, like a quiet 'well done', "
            "notes ringing out softly, no drums, no other instruments.", 1.8, 0.6, False),
    "room": ("Quiet ambience of a calm library study room: a soft air-conditioning hum, very distant muffled "
             "footsteps, an occasional faint page turn. No voices, no music, steady and even throughout.", 20.0, 0.4, True),
}


def present(out: Path) -> list[str]:
    """The sounds whose files are there, in the order of SOUNDS."""
    return [name for name in SOUNDS if (out / f"{name}.mp3").is_file()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Make the page's cue sounds with ElevenLabs Sound Effects.")
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--only", default="", help="comma-separated sound names to make again: " + ", ".join(SOUNDS))
    parser.add_argument("--dry-run", action="store_true", help="print the prompts; send nothing")
    args = parser.parse_args(argv)
    only = [n.strip() for n in args.only.split(",") if n.strip()]
    unknown = [n for n in only if n not in SOUNDS]
    if unknown:
        print(f"No sound is named {unknown[0]}: choose from {', '.join(SOUNDS)}.", file=sys.stderr)
        return 2
    if args.dry_run:
        for name, (prompt, seconds, influence, loop) in SOUNDS.items():
            print(f"{name}.mp3: {seconds:g} s, prompt influence {influence:g}" + (", loops" if loop else "") + f"\n  {prompt}")
        return 0
    settings = load_settings()
    key = Partners(settings.state_dir).key("elevenlabs_key")
    if not key:
        print("This needs an ElevenLabs key: put ELEVENLABS_API_KEY in .env, or save the key on the Settings page.", file=sys.stderr)
        return 1
    eleven = ElevenLabs(key, timeout=180)
    args.out.mkdir(parents=True, exist_ok=True)
    failed = 0
    for name, (prompt, seconds, influence, loop) in SOUNDS.items():
        file = args.out / f"{name}.mp3"
        if (only and name not in only) or (not only and file.is_file()):
            continue
        try:
            file.write_bytes(eleven.sound_effect(prompt, seconds, influence, loop))
            print(f"{name}: wrote {file.name}")
        except ModelError as exc:
            failed += 1
            print(f"{name}: no sound was made ({exc}).", file=sys.stderr)
    (args.out / "sounds.json").write_text(json.dumps(present(args.out)) + "\n", encoding="utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
