"""Review audio: one MP3 of about two minutes for the cards due today, to hear away from the screen.

For each due card, the friend who made it asks its question in that friend's ElevenLabs voice and a pause leaves
time to answer out loud. Then comes what the learner already explained well: for points explained on their own,
the friend names the point and the learner's own words for it (the last quote the session kept) are read in
the learner's cloned voice (`review-audio --sample`, make_own_voice). Never the lesson's own sentence. ffmpeg
joins the clips with silence between them.
"""

from __future__ import annotations

import datetime
import json
import mimetypes
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

from . import session
from .config import FRIENDS, Settings
from .elevenlabs import VOICE_ID, ElevenLabs, tagged
from .lessons import find_lesson
from .llm import ModelError
from .partners import Partners
from .session import SPOKEN_PER_SECOND
from .store import Store, _own
from .voice import _cached

CLIP_FORMAT = "mp3_44100_128"
ANSWER_PAUSE = 6.0   # seconds to answer out loud after a question
GAP = 1.0            # seconds between the clips of one card, and between cards
NO_OWN_VOICE = "No cloned voice yet, so your own words are left out: run review-audio once with --sample."
MAX_SAMPLE = 10 * 1024 * 1024  # bytes of a voice sample


def narrator_voice(state_dir: Path | str) -> str:
    """The learner's cloned voice id, as make_own_voice saved it, or ""."""
    try:
        voice_id = str(json.loads((Path(state_dir) / "narrator_voice.json").read_text(encoding="utf-8"))["voice_id"])
    except (OSError, ValueError, KeyError, TypeError):
        return ""
    return voice_id if VOICE_ID.match(voice_id) else ""


def make_own_voice(settings: Settings, sample: Path, partners: Partners | None = None, say: Callable[[str], object] = print) -> int:
    """Makes the learner's cloned voice from a recording of their own voice and saves its id. Returns the exit
    code. Use only a recording of your own voice."""
    key = (partners or Partners(settings.state_dir)).key("elevenlabs_key")
    if not key:
        say("This needs an ElevenLabs key: put ELEVENLABS_API_KEY in .env, or save the key on the Settings page.")
        return 1
    try:
        recording = Path(sample).read_bytes()
    except OSError:
        recording = b""
    if not recording or len(recording) > MAX_SAMPLE:
        say("The sample must be a recording of at most 10 MB.")
        return 2
    mime = mimetypes.guess_type(Path(sample).name)[0] or "audio/mpeg"
    try:
        voice_id = ElevenLabs(key, timeout=180).clone_voice("Ducklet narrator", recording, Path(sample).name, mime)
    except ModelError as exc:
        say(f"No voice was made ({exc}).")
        return 1
    saved = Path(settings.state_dir) / "narrator_voice.json"
    saved.parent.mkdir(parents=True, exist_ok=True)
    saved.write_text(json.dumps({"voice_id": voice_id}) + "\n", encoding="utf-8")
    say("Made your cloned voice.")
    return 0


def end_of_today(now: float) -> float:
    """Midnight at the end of the local day that `now` falls in."""
    day = datetime.datetime.fromtimestamp(now).date() + datetime.timedelta(days=1)
    return datetime.datetime.combine(day, datetime.time()).timestamp()


def _words(text: str) -> str:
    return " ".join(str(text).split())


def quote_of(st: dict, point: dict | None, lesson_text: str = "") -> str:
    """The learner's latest words for a point that are their own: not holding the lesson's own sentence and not
    mostly taken from the lesson or the point's answer. "" when there are none."""
    statement = _words((point or {}).get("statement", "")).lower().rstrip(".")
    answer = f"{(point or {}).get('statement', '')} {(point or {}).get('why', '')}"
    for quote in reversed([_words(q) for q in st.get("quotes") or []]):
        if not quote or (statement and statement in quote.lower()):
            continue
        if session._borrowed(quote, lesson_text) or session._borrowed(quote, answer):
            continue
        return quote
    return ""


def friend_of(sessions: list[dict], card: dict, default: str) -> str:
    """The friend of the latest session that made the card."""
    made = [s for s in sessions if card["id"] in (s.get("cards_made") or [])]
    friend = made[-1].get("friend") if made else None
    return friend if friend in FRIENDS else default


def seconds(text: str) -> float:
    return len(text.split()) / SPOKEN_PER_SECOND


def lead_in(name: str) -> str:
    """The friend's fixed line before the learner's own words for a point."""
    return f"You explained {name} well. Here is how you put it."


def plan(settings: Settings, minutes: float = 2.0, now: float | None = None, own_voice: bool = True) -> dict:
    """What the review audio holds, within about `minutes`:

    `cards`: the due cards, oldest due first, as `{"card", "friend", "question"}` (at least one when any is due);
    `own`: then points explained on their own, the most recent first, as `{"lesson", "point", "friend", "lead",
    "words"}`: not a point already in `cards`, only where the latest finished session that covered the point
    has it on their own, never words that hold the lesson's own sentence (at least one when any exists).
    `own` is empty without a cloned voice."""
    store = Store(settings.state_dir)
    now = now or time.time()
    sessions = store.sessions()
    default = store.settings()["friend"] or "mia"
    cards, own, total = [], [], 0.0
    for card in store.due_cards(end_of_today(now)):
        if find_lesson(settings.lessons_dir, card["lesson"]) is None:
            continue
        question = _words(card["front"])
        length = seconds(question) + ANSWER_PAUSE + GAP
        if cards and total + length > minutes * 60:
            break
        cards.append({"card": card, "friend": friend_of(sessions, card, default), "question": question})
        total += length
    if not own_voice:
        return {"cards": cards, "own": own}
    seen = {(c["card"]["lesson"], c["card"]["point"]) for c in cards}
    lessons: dict = {}
    for sess in reversed(sessions):  # the most recent first: its state of a point is the latest one
        if not sess.get("done") or not sess.get("turn"):
            continue
        key = sess.get("lesson")
        if key not in lessons:
            lessons[key] = find_lesson(settings.lessons_dir, str(key or ""))
        lesson = lessons[key]
        for pid, st in (sess.get("points") or {}).items():
            if (key, pid) in seen or lesson is None or lesson.point(pid) is None:
                continue
            seen.add((key, pid))
            words = quote_of(st, lesson.point(pid), lesson.text) if _own(st) else ""
            if not words:
                continue
            friend = sess.get("friend") if sess.get("friend") in FRIENDS else default
            lead = lead_in(lesson.point(pid)["name"])
            length = seconds(lead) + GAP + seconds(words) + GAP
            if own and total + length > minutes * 60:
                return {"cards": cards, "own": own}
            own.append({"lesson": key, "point": pid, "friend": friend, "lead": lead, "words": words})
            total += length
    return {"cards": cards, "own": own}


def _clip(settings, eleven, voice_id: str, text: str) -> bytes:
    model = settings.eleven_voice_model
    return _cached(settings, f"elevenlabs|{model}|{voice_id}|{CLIP_FORMAT}|{text}",
                   lambda: eleven.speak(voice_id, text, model, audio_format=CLIP_FORMAT), suffix=".mp3")


def join(parts: list, out: Path, run: Callable[..., object] = subprocess.run) -> None:
    """One MP3 from clip files and silences (a number of seconds), in order, through ffmpeg."""
    args, chains = ["ffmpeg", "-v", "error", "-y"], []
    for i, part in enumerate(parts):
        args += ["-f", "lavfi", "-t", f"{part:g}", "-i", "anullsrc=r=44100:cl=mono"] if isinstance(part, (int, float)) else ["-i", str(part)]
        chains.append(f"[{i}:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=mono[a{i}]")
    graph = ";".join(chains) + ";" + "".join(f"[a{i}]" for i in range(len(parts))) + f"concat=n={len(parts)}:v=0:a=1[out]"
    run(args + ["-filter_complex", graph, "-map", "[out]", "-c:a", "libmp3lame", "-b:a", "128k", str(out)], check=True)


def build(settings: Settings, out: Path | None = None, minutes: float = 2.0, now: float | None = None,
          partners: Partners | None = None, run: Callable[..., object] = subprocess.run, say: Callable[[str], object] = print) -> int:
    """Makes the review MP3 and returns the exit code. `say` gets every line for the learner."""
    partners = partners or Partners(settings.state_dir)
    key = partners.key("elevenlabs_key")
    if not key:
        say("This needs an ElevenLabs key: put ELEVENLABS_API_KEY in .env, or save the key on the Settings page.")
        return 1
    if not shutil.which("ffmpeg"):
        say("This needs ffmpeg: install it, then run this again.")
        return 1
    mine = narrator_voice(settings.state_dir)
    if not mine:
        say(NO_OWN_VOICE)
    made = plan(settings, minutes, now, own_voice=bool(mine))
    if not made["cards"] and not made["own"]:
        say("Nothing is due today, and there are no words of your own to play back yet.")
        return 0
    voices = partners.voices()
    missing = sorted({FRIENDS[i["friend"]]["name"] for i in made["cards"] + made["own"] if i["friend"] not in voices})
    if missing:
        say(f"No ElevenLabs voice yet for {', '.join(missing)}: run scripts/design_voices.py.")
        return 1
    eleven = ElevenLabs(key, timeout=180)
    stamp = datetime.datetime.fromtimestamp(now or time.time()).strftime("%Y-%m-%d")
    out = Path(out) if out else Path(settings.state_dir) / f"review-{stamp}.mp3"
    with tempfile.TemporaryDirectory() as tmp:
        parts: list = []
        try:
            for n, item in enumerate(made["cards"]):
                ask = Path(tmp) / f"{n}-ask.mp3"
                ask.write_bytes(_clip(settings, eleven, voices[item["friend"]],
                                      tagged(item["question"], "curious", settings.eleven_voice_model)))
                parts += [ask, ANSWER_PAUSE, GAP]
            for n, item in enumerate(made["own"]):
                lead, said = Path(tmp) / f"{n}-lead.mp3", Path(tmp) / f"{n}-own.mp3"
                lead.write_bytes(_clip(settings, eleven, voices[item["friend"]], item["lead"]))
                said.write_bytes(_clip(settings, eleven, mine, item["words"]))
                parts += [lead, GAP, said, GAP]
        except ModelError as exc:
            say(f"No review audio was made ({exc}).")
            return 1
        out.parent.mkdir(parents=True, exist_ok=True)
        try:
            join(parts[:-1], out, run)
        except (OSError, subprocess.CalledProcessError):
            say("ffmpeg could not join the clips.")
            return 1
    cards, own = len(made["cards"]), len(made["own"])
    say(f"Wrote {out}: {cards} {'card' if cards == 1 else 'cards'}, then {own} {'point' if own == 1 else 'points'} in your own words.")
    return 0
