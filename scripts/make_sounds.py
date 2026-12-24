"""Makes the page's three cue sounds with ElevenLabs Sound Effects: one MP3 file per sound.

    python scripts/make_sounds.py --dry-run         # prints the prompts; needs no key and sends nothing
    python scripts/make_sounds.py                   # makes the sounds that are not there yet
    python scripts/make_sounds.py --only chime,end  # makes these again

The files go to `src/ducklet/ui/assets/sounds/` as `chime.mp3`, `end.mp3` and `room.mp3`, next to
`sounds.json`, the list of the sounds that are there, which the page reads (see ui/sounds.js). A sound that is
missing, or a file that does not play, leaves the page's own synthesized sound in its place. The key is read
from the environment, `.env` or the Settings page, and is never printed.
"""
# /// script
# requires-python = ">=3.10"
# dependencies = ["cryptography==51.0.1"]
# ///

from __future__ import annotations

import argparse
import json
from pathlib import Path

import evalkit
from evalkit import ROOT

from ducklet.config import load_settings
from ducklet.elevenlabs import ElevenLabs
from ducklet.llm import ModelError
from ducklet.voice_settings import VoiceSettings

OUT = ROOT / "src" / "ducklet" / "ui" / "assets" / "sounds"
# name: the prompt, its length in seconds, how closely the service follows the words (0 to 1), and whether it loops
SOUNDS = {
    "chime": (
        "A soft, warm two-note marimba chime, the second note higher, gentle wooden mallets, short natural "
        "decay, close and dry, no reverb tail, no other sounds.",
        0.8,
        0.6,
        False,
    ),
    "end": (
        "A short, gentle three-note rising phrase on a soft marimba, warm and calm, like a quiet 'well done', "
        "notes ringing out softly, no drums, no other instruments.",
        1.8,
        0.6,
        False,
    ),
    "room": (
        "Quiet ambience of a calm library study room: a soft air-conditioning hum, very distant muffled "
        "footsteps, an occasional faint page turn. No voices, no music, steady and even throughout.",
        20.0,
        0.4,
        True,
    ),
}


def present(out: Path) -> list[str]:
    """The sounds whose files are there, in the order of SOUNDS."""
    return [name for name in SOUNDS if (out / f"{name}.mp3").is_file()]


def sound_list(text: str) -> list[str]:
    names = [n.strip() for n in text.split(",") if n.strip()]
    for name in names:
        if name not in SOUNDS:
            raise argparse.ArgumentTypeError(f"no sound is named {name}: choose from {', '.join(SOUNDS)}")
    return names


def make(eleven: ElevenLabs, out: Path, name: str) -> bool:
    prompt, seconds, influence, loop = SOUNDS[name]
    file = out / f"{name}.mp3"
    try:
        file.write_bytes(eleven.sound_effect(prompt, seconds, influence, loop))
    except ModelError as exc:
        evalkit.say(f"{name}: no sound was made ({exc}).")
        return False
    evalkit.say(f"{name}: wrote {file.name}")
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=OUT, help="the folder for the MP3 files")
    parser.add_argument(
        "--only", type=sound_list, default=[], help="make these again, comma-separated: " + ", ".join(SOUNDS)
    )
    parser.add_argument("--yes", action="store_true", help="agree to what the dry run shows, without a question")
    parser.add_argument("--dry-run", action="store_true", help="print the prompts; send nothing")
    args = parser.parse_args(argv)

    def work() -> int:
        todo = args.only or [name for name in SOUNDS if not (args.out / f"{name}.mp3").is_file()]
        if args.dry_run:
            for name, (prompt, seconds, influence, loop) in SOUNDS.items():
                evalkit.say(
                    f"{name}.mp3: {seconds:g} s, prompt influence {influence:g}{', loops' if loop else ''}\n  {prompt}"
                )
            seconds = sum(SOUNDS[n][1] for n in todo)
            evalkit.say(f"{seconds:g} seconds of sound would be paid for ({', '.join(todo) or 'none'}).")
            evalkit.finish({"sounds": todo, "seconds": seconds, "sent": 0})
            return 0
        if not todo:
            evalkit.say("Every sound is there. Name sounds with --only to make them again.")
            evalkit.finish({"made": [], "failed": [], "seconds": 0})
            return 0
        key = VoiceSettings(load_settings().state_dir).key("elevenlabs_key")
        if not key:
            evalkit.say(
                "This needs an ElevenLabs key: put ELEVENLABS_API_KEY in .env, or save the key on the Settings page."
            )
            return 2
        eleven = ElevenLabs(key, timeout=180)
        try:
            eleven.check()  # free: does the service take the key?
        except ModelError as exc:
            evalkit.say(f"ElevenLabs did not take the key: {exc}")
            return 1
        seconds = sum(SOUNDS[n][1] for n in todo)
        by = evalkit.agreed(args.yes, f"{len(todo)} sounds, {seconds:g} seconds, at ElevenLabs.")
        args.out.mkdir(parents=True, exist_ok=True)
        made: list[str] = []
        try:
            for name in todo:
                if make(eleven, args.out, name):
                    made.append(name)
        finally:  # what was used is written down for a stopped run too
            used = sum(SOUNDS[n][1] for n in made)
            evalkit.spent("make_sounds", by, "seconds", seconds, used)
        (args.out / "sounds.json").write_text(json.dumps(present(args.out)) + "\n", encoding="utf-8")
        evalkit.finish({"made": made, "failed": [n for n in todo if n not in made], "seconds": used})
        return 0 if len(made) == len(todo) else 1

    return evalkit.guarded(work)


if __name__ == "__main__":
    raise SystemExit(main())
