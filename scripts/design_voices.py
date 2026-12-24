"""Makes one ElevenLabs voice per friend from a description of how that friend sounds, and saves the voice ids
where the app reads them (`.ducklet/elevenlabs_voices.json`).

    python scripts/design_voices.py --dry-run          # prints what would be sent for each friend; needs no key
    python scripts/design_voices.py                    # makes the voices; uses the key saved in Settings, or ELEVENLABS_API_KEY
    python scripts/design_voices.py --friends mia,leo  # only these friends, for example to make a voice again
    python scripts/design_voices.py --use mia=<voice id>,leo=<voice id>   # use voices your account already has

Making a voice needs a paid ElevenLabs plan. On the free plan, pick voices from your account's voice list and
save their ids with --use; nothing is sent.

The key is read from the Settings page, the environment or `.env` and is never printed. Each voice's preview is saved next to the
ids as `.ducklet/voice-previews/<friend>.mp3`, so you can hear it before using it. A friend who already has
a voice is left alone unless named with --friends.
"""
# /// script
# requires-python = ">=3.10"
# dependencies = ["cryptography==51.0.1"]
# ///

from __future__ import annotations

import argparse
import os
from collections.abc import Collection

import evalkit

from ducklet import session
from ducklet.config import FRIENDS, load_settings
from ducklet.elevenlabs import ElevenLabs
from ducklet.llm import ModelError
from ducklet.voice_settings import VOICE_ID, VoiceSettings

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


def friend_list(text: str) -> list[str]:
    names = [f.strip() for f in text.split(",") if f.strip()]
    for name in names:
        if name not in FRIENDS:
            raise argparse.ArgumentTypeError(f"unknown friend: {name}. Friends: {', '.join(FRIENDS)}")
    return names


def voice_pairs(text: str) -> dict[str, str]:
    """`friend=voice id` pairs. Nothing is saved unless every pair is good and names another friend."""
    out: dict[str, str] = {}
    for pair in filter(None, (part.strip() for part in text.split(","))):
        friend, _, voice = (part.strip() for part in pair.partition("="))
        if friend not in FRIENDS or friend in out or not VOICE_ID.match(voice):
            raise argparse.ArgumentTypeError(
                f"Not saved: {friend or pair}. Write friend=voice id, each friend once, from: {', '.join(FRIENDS)}"
            )
        out[friend] = voice
    if not out:
        raise argparse.ArgumentTypeError("Not saved: no friend=voice id pair")
    return out


def dry_run(friends: Collection[str]) -> int:
    letters = 0
    for friend in friends:
        letters += len(sample(friend))
        evalkit.say(f"{FRIENDS[friend]['name']}\n  description: {description(friend)}\n  sample: {sample(friend)}\n")
    evalkit.say(f"{letters} characters of speech would be paid for.")
    evalkit.finish({"friends": list(friends), "characters": letters, "sent": 0})
    return 0


def make(eleven: ElevenLabs, saved: VoiceSettings, friend: str) -> bool:
    """One voice, kept at once, so that it is never paid for twice."""
    name = FRIENDS[friend]["name"]
    try:
        voice_id, preview = eleven.design_voice(f"Ducklet {name}", description(friend), sample(friend))
    except ModelError as exc:
        evalkit.say(f"{name}: no voice was made ({exc}).")
        return False
    saved.save_voices({friend: voice_id})
    where = ""
    if preview:
        file = saved.dir / "voice-previews" / f"{friend}.mp3"
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(preview)
        where = f", preview in {os.path.relpath(file)}"
    evalkit.say(f"{name}: voice {voice_id}{where}")
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="print what would be sent for each friend; send nothing")
    parser.add_argument("--yes", action="store_true", help="agree to what the dry run shows, without a question")
    parser.add_argument(
        "--friends", type=friend_list, default=[], help="only these, comma-separated (default: all without a voice)"
    )
    parser.add_argument(
        "--use", type=voice_pairs, help="friend=voice id pairs, comma-separated: save these ids and make nothing"
    )
    args = parser.parse_args(argv)

    def work() -> int:
        if args.dry_run:
            return dry_run(args.friends or FRIENDS)
        saved = VoiceSettings(load_settings().state_dir)  # of the folder the app is run from
        if args.use:
            saved.save_voices(args.use)
            evalkit.say("Saved a voice for: " + ", ".join(FRIENDS[f]["name"] for f in args.use) + ".")
            evalkit.finish({"saved": list(args.use), "sent": 0})
            return 0
        key = saved.key("elevenlabs_key")
        if not key:
            evalkit.say(
                "This needs an ElevenLabs key: put ELEVENLABS_API_KEY in .env, or save the key on the Settings page."
            )
            return 2
        todo = args.friends or [f for f in FRIENDS if f not in saved.voices()]
        if not todo:
            evalkit.say("Every friend already has a voice. Name friends with --friends to make theirs again.")
            evalkit.finish({"made": [], "failed": [], "characters": 0})
            return 0
        eleven = ElevenLabs(key, timeout=180)
        try:
            eleven.check()  # free: does the service take the key?
        except ModelError as exc:
            evalkit.say(f"ElevenLabs did not take the key: {exc}")
            return 1
        letters = sum(len(sample(f)) for f in todo)
        by = evalkit.agreed(args.yes, f"{len(todo)} voices, {letters} characters of speech, at ElevenLabs.")
        made: list[str] = []
        try:
            for friend in todo:
                if make(eleven, saved, friend):
                    made.append(friend)
        finally:  # what was used is written down for a stopped run too
            used = sum(len(sample(f)) for f in made)
            evalkit.spent("design_voices", by, "characters", letters, used)
        evalkit.finish({"made": made, "failed": [f for f in todo if f not in made], "characters": used})
        return 0 if len(made) == len(todo) else 1

    return evalkit.guarded(work)


if __name__ == "__main__":
    raise SystemExit(main())
