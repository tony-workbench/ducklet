"""Makes one ElevenLabs voice per friend from a description of how that friend sounds, and saves the voice ids where the app reads
them (`.studyfriend/elevenlabs_voices.json`).

    python scripts/design_voices.py --dry-run          # prints what would be sent for each friend; needs no key
    python scripts/design_voices.py                    # makes the voices; needs ELEVENLABS_API_KEY
    python scripts/design_voices.py --friends mia,leo  # only these friends, for example to make a voice again
    python scripts/design_voices.py --use mia=<voice id>,leo=<voice id>   # use voices your account already has

Making a voice needs a paid ElevenLabs plan. On the free plan, pick voices from your account's voice list and
save their ids with --use; nothing is sent.

The key is read from the environment or `.env` and is never printed. Each voice's preview is saved next to the
ids as `.studyfriend/voice-previews/<friend>.mp3`, so you can hear it before using it. A friend who already has
a voice is left alone unless named with --friends.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from studyfriend import session  # noqa: E402
from studyfriend.config import FRIENDS, load_settings  # noqa: E402
from studyfriend.elevenlabs import ElevenLabs  # noqa: E402
from studyfriend.llm import ModelError  # noqa: E402
from studyfriend.partners import VOICE_ID, Partners  # noqa: E402

SAMPLE_LINES = ("hello", "stuck", "why", "next")  # the friend's own fixed lines: what the preview says


# How each friend sounds, written so that no two are alike: pitch, texture, pace and accent. A description of
# the persona alone gives every friend of one gender nearly the same voice.
SOUND = {
    "mia": "Young American woman, early twenties. Bright, light, high-pitched voice with a smile in it; quick pace, "
           "rising curious intonation, animated and bubbly.",
    "rin": "Young woman, early twenties, with a soft, clear southern English (British) accent. Medium-low pitch, smooth "
           "and calm, crisp diction, measured even pace, composed and precise.",
    "roxy": "Young American woman, early twenties. Low, husky, slightly raspy voice with vocal fry; slow, lazy, "
            "drawn-out delivery; flat deadpan intonation, unimpressed and laid-back.",
    "leo": "Young American man, early twenties. Soft, warm baritone, a little breathy and quiet; slow, thoughtful pace "
           "with small pauses; dry, understated tone.",
    "kai": "Young Australian man, early twenties. Bright, energetic tenor, loud and playful, a fast talker who laughs "
           "easily, big expressive ups and downs in pitch.",
}
RECORDING = " Natural, conversational, clean close-mic studio recording, no background noise."


def description(friend: str) -> str:
    """The friend as a voice: how they sound, never what they think."""
    return SOUND[friend] + RECORDING


def sample(friend: str) -> str:
    """What the preview says: between 100 and 1000 characters, as the service asks."""
    lines = session.FIXED[friend]
    return " ".join(lines[key].format(title="self-attention") for key in SAMPLE_LINES)[:1000]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Make one ElevenLabs voice per friend from the friend's persona.")
    parser.add_argument("--dry-run", action="store_true", help="print the description and sample for each friend; send nothing")
    parser.add_argument("--friends", default="", help="comma-separated friends (default: every friend without a voice)")
    parser.add_argument("--use", default="", help="friend=voice id pairs, comma-separated: save these ids and make nothing")
    args = parser.parse_args(argv)
    if args.use:
        pairs = [tuple(part.strip() for part in pair.split("=", 1)) for pair in args.use.split(",") if pair.strip()]
        wrong = [pair[0] for pair in pairs if len(pair) != 2 or pair[0] not in FRIENDS or not VOICE_ID.match(pair[1])]
        wrong += sorted({f for f, *_ in pairs if [p[0] for p in pairs].count(f) > 1} - set(wrong))
        if wrong or not pairs:  # nothing is saved unless every pair is good
            print(f"Not saved: {', '.join(wrong) or args.use}. Write friend=voice id, each friend once, from: {', '.join(FRIENDS)}.", file=sys.stderr)
            return 2
        Partners(load_settings().state_dir).save_voices(dict(pairs))
        print("Saved a voice for: " + ", ".join(FRIENDS[f]["name"] for f, _ in pairs) + ".")
        return 0
    named = [f.strip() for f in args.friends.split(",") if f.strip()]
    unknown = [f for f in named if f not in FRIENDS]
    if unknown:
        print(f"Unknown friend: {unknown[0]}. Friends: {', '.join(FRIENDS)}.", file=sys.stderr)
        return 2
    if args.dry_run:
        for friend in named or FRIENDS:
            print(f"{FRIENDS[friend]['name']}\n  description: {description(friend)}\n  sample: {sample(friend)}\n")
        return 0
    settings = load_settings()  # the folder the app is run from: its .env and its .studyfriend/
    partners = Partners(settings.state_dir)
    key = partners.key("elevenlabs_key")
    if not key:
        print("This needs an ElevenLabs key: put ELEVENLABS_API_KEY in .env, or save the key on the Settings page.", file=sys.stderr)
        return 1
    todo = named or [f for f in FRIENDS if f not in partners.voices()]
    if not todo:
        print("Every friend already has a voice. Name friends with --friends to make theirs again.")
        return 0
    eleven = ElevenLabs(key, timeout=180)
    previews = Path(settings.state_dir) / "voice-previews"
    failed = 0
    for friend in todo:
        name = FRIENDS[friend]["name"]
        try:
            voice_id, preview = eleven.design_voice(f"Ducklet {name}", description(friend), sample(friend))
        except ModelError as exc:
            failed += 1
            print(f"{name}: no voice was made ({exc}).", file=sys.stderr)
            continue
        partners.save_voices({friend: voice_id})
        if preview:
            previews.mkdir(parents=True, exist_ok=True)
            (previews / f"{friend}.mp3").write_bytes(preview)
        print(f"{name}: voice {voice_id}" + (f", preview in {os.path.relpath(previews / (friend + '.mp3'))}" if preview else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
