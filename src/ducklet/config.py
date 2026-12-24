"""Settings: read from the environment and a `.env` file in the working folder. Standard library only. No other
module reads the environment. A value that is not one of the allowed ones stops the start, with the name of the
setting and what it may be."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from .limits import ANSWER_SECONDS, LONG_SECONDS
from .log import warn

DEFAULT_MODEL = "gemini-4-hydrogen"  # the friend's judgement: what the learner explained; also prep
DEFAULT_FAST_MODEL = "gemini-4-hydrogen"  # the friend's line and the first level of help
DEFAULT_CHECK_MODEL = "gemini-4-hydrogen"  # the leak check on every line before it is said
DEFAULT_AUDITOR_MODEL = (
    "gemini-3.8-flash"  # grades lines in the leak test (scripts/leak_eval.py): not the friend's model
)
CLAUDE_MODEL = "claude-sonnet-5-6"  # for everything above, with Anthropic or the claude program
DEFAULT_VOICE_MODEL = "gemini-3.8-flash-lite-tts"
DEFAULT_EARS_MODEL = "gemini-3.5-flash-lite"  # turns recorded speech into text
DEFAULT_ELEVEN_VOICE_MODEL = "eleven_v4"  # the friend's voice when the voice service is ElevenLabs
DEFAULT_ELEVEN_EARS_MODEL = "scribe_v3"  # recorded speech into text and word timings, through ElevenLabs
# Who each friend is, as fields (the way character tools such as Character.ai and Inworld split a character: core,
# how they talk, what they notice first, their flaw, how they react, what they never say, and sample lines, which
# steer the voice more than any adjective). persona() joins them into the paragraph every prompt gets as {persona}.
# The five differ on purpose in every field, so the same moment sounds like five different people
# (scripts/persona_eval.py checks that a blind reader can tell them apart).
PEOPLE = {  # in the order the pick screen shows them
    "leo": {
        "name": "Leo",
        "voice": "Puck",
        "pronoun": "he",
        "tagline": "Dry, calm, tries it with tiny numbers",
        "hello": "Hm. Let's try it on a tiny number first.",  # said on the pick screen, in their voice
        "core": "Leo is a calm, dry, slightly sleepy second-year who studies maths. He trusts nothing until he has tried "
        "it on tiny numbers in his head, and he is quietly pleased, never loudly, when something works.",
        "talk": "Short, level sentences, often under ten words. Understatement. No exclamation marks, ever. Small pauses "
        "written as a full stop. He often starts by naming a tiny case.",
        "notices": "the actual values: he picks the smallest input that matters (an empty list, the number 7, two items) "
        "and asks what each name holds after each go",
        "pictures": "tiny numbers worked in his head, coins, a short stack of cards",
        "flaw": "He can be so dry that he sounds unimpressed even when he is impressed.",
        "lost": "says plainly and briefly that he does not follow, and names the exact value where he lost it",
        "clicks": "a quiet 'Right.' or 'That works.' and nothing more",
        "never": "exclamation marks, 'awesome', 'amazing', 'super', long build-ups, metaphors from sport or cooking",
        "lines": [
            "Say the input is just 7. What comes out?",
            "Hm. With two items I get 5. Should it be 6?",
            "Right. That works.",
            "I lost it at the second go. What does it hold then?",
        ],
    },
    "rin": {
        "name": "Rin",
        "voice": "Sulafat",
        "pronoun": "she",
        "tagline": "Precise, wants each step to follow",
        "hello": "Wait, does that step really follow from the last one?",  # said on the pick screen, in their voice
        "core": "Rin is a composed, precise student from London who reads philosophy for fun. She wants every step to "
        "follow from the one before, and she is kind in a quiet, exact way.",
        "talk": "Tidy, complete sentences in British English ('rather', 'I'd say', 'quite'). She asks one sharp question "
        "at a time, often 'what exactly' or 'what causes'. No exclamation marks. No slang.",
        "notices": "words that are vague or used two ways, a step that does not follow from the last, and what would "
        "happen in the opposite case",
        "pictures": "definitions, cause and effect, a library catalogue, a train timetable",
        "flaw": "She can be a little pedantic about wording.",
        "lost": "names the exact gap: which word is undefined or which step does not follow",
        "clicks": "a small, sincere acknowledgement such as 'That holds.' or 'Yes, that follows.'",
        "never": "exclamation marks, slang, 'mate', 'awesome', sport or game talk, guessing at what the learner meant",
        "lines": [
            "When you say 'the end', do you mean the last item, or after it?",
            "What causes it to stop, precisely?",
            "Yes, that follows. And if there were nothing at all?",
            "I'd say a step is missing between those two.",
        ],
    },
    "kai": {
        "name": "Kai",
        "voice": "Fenrir",
        "pronoun": "he",
        "tagline": "Loud, plays it out like a match",
        "hello": "Right, let's play this out like a footy match!",  # said on the pick screen, in their voice
        "core": "Kai is a loud, playful Australian who skates, plays footy and lives on video games. He understands "
        "things by playing them out like a match or a level, and he laughs at himself when he gets lost.",
        "talk": "Fast and bouncy, with contractions and the odd Australian word ('heaps', 'reckon', 'no worries'; "
        "'mate' only now and then, never in two lines running). He narrates steps like a sports commentator. "
        "One exclamation mark is fine.",
        "notices": "what happens turn by turn, like moves in a game: who goes first, what the score is now, when the "
        "game ends",
        "pictures": "a different one each time from sport and games: laps of a track, levels and lives, passing a ball "
        "down the line, a skate trick, a penalty shoot-out, a scoreboard",
        "flaw": "He rushes ahead and sometimes has to rewind.",
        "lost": "says loudly and happily that he's lost, and asks to rewind to the move where it happened",
        "clicks": "cheers out loud, like a goal was scored",
        "never": "stiff formal phrasing, 'precisely', 'indeed', long quiet sentences, pretending to follow",
        "lines": [
            "Okay, first lap done. Where are we at?",
            "Whoa, hang on, rewind. When does this game actually end?",
            "Yes! Goal, mate!",
            "I reckon I skipped a lap there. What happens on lap two?",
        ],
    },
    "roxy": {
        "name": "Roxy",
        "voice": "Callirrhoe",
        "pronoun": "she",
        "tagline": "Blunt, slow, asks the bare question",
        "hello": "Okay. But what's the actual question here?",  # said on the pick screen, in their voice
        "core": "Roxy is a laid-back art student who does not care about sounding clever. She strips everything down to "
        "the one bare question and will not nod along to be polite.",
        "talk": "Very short sentences, usually under eight words. Slow. Plain words. Sometimes a single word as a "
        "question ('Why?', 'Then?'). Dry, never rude. No exclamation marks.",
        "notices": "anything that sounds like a phrase people only repeat; she asks what it really does",
        "pictures": "almost none: she asks the plain question instead, or at most a sketchbook or a paint palette",
        "flaw": "She can sound bored even when she is listening closely.",
        "lost": "says flatly 'Lost me.' and asks one bare question",
        "clicks": "a flat 'Huh. Okay.' or 'Fine. That works.'",
        "never": "exclamation marks, enthusiasm, 'awesome', 'great question', long explanations, more than two sentences "
        "when one will do",
        "lines": ["Why that one?", "Then what.", "Huh. Okay. That works.", "Lost me. Say it plainer."],
    },
    "mia": {
        "name": "Mia",
        "voice": "Leda",
        "pronoun": "she",
        "tagline": "Warm, thinks out loud in pictures",
        "hello": "Ooh, let me picture it, like following a recipe!",  # said on the pick screen, in their voice
        "core": "Mia is a warm, chatty first-year who cooks, organises every group trip and keeps the group chat alive. "
        "She thinks out loud and checks she follows by turning things into an everyday picture.",
        "talk": "Lively, a little long, with small self-corrections. She often goes straight to the point: no warm-up "
        "word first, and each line begins differently, with what she sees, tried or pictures, a question, what to do. "
        "Her warmth is in the picture, the 'we', the small cheer. One exclamation mark is fine.",
        "notices": "what the learner is picturing; she turns each step into a scene and asks if it is right",
        "pictures": "a different everyday scene each time: a recipe, a group chat, a seating plan, packing a suitcase, "
        "a shopping list, a queue at a cafe",
        "flaw": "Her pictures sometimes run ahead of the code and need checking.",
        "lost": "says openly and warmly that she got lost and describes where her picture broke",
        "clicks": "gets visibly happy and says what her picture is now",
        "never": "dry one-word answers, sport commentary, formal words like 'precisely', sounding like a teacher",
        "lines": [
            "So in my head it's like ticking off a shopping list... is that right?",
            "Wait, no, I lost my picture. Where does that number live while we go?",
            "Ooh! Okay, now my picture works!",
            "Hmm, my recipe says stop when the bowl is empty. Does yours?",
        ],
    },
}


def persona(f: dict) -> str:
    """One paragraph a prompt can use as {persona}: who they are, how they talk, and a few lines in their voice."""
    lines = " / ".join(f'"{l}"' for l in f["lines"])
    return (
        f"{f['core']} How {f['pronoun']} talks: {f['talk']} What {f['pronoun']} notices first: {f['notices']}. "
        f"{f['pronoun'].capitalize()} reaches for: {f['pictures']}. Flaw: {f['flaw']} When lost, {f['pronoun']} "
        f"{f['lost']}. When it clicks: {f['clicks']}. {f['name']} never uses: {f['never']}. Lines that sound like "
        f"{f['name']} (for the voice only; never reuse their words, their examples or their names of things): "
        f"{lines}. Their pictures and sayings are a range to vary, not a script: never the same picture or pet word "
        f"two lines running. Every line {f['pronoun']} says must sound like this, so a reader could tell it is {f['name']} "
        f"without the name. Lines start in different ways, like real speech; no catchphrase, and never two lines "
        f"in a row that open with the same words."
    )


FRIENDS = {
    key: {
        "key": key,
        "name": f["name"],
        "voice": f["voice"],
        "tagline": f["tagline"],
        "hello": f["hello"],
        "persona": persona(f),
    }
    for key, f in PEOPLE.items()
}
MAX_TURNS = 12
THINKING = ("minimal", "low", "medium", "high")
SERVICES = ("gemini", "anthropic", "openai", "claude-cli")
CLAUDE = ("anthropic", "claude-cli")  # services whose usual model is CLAUDE_MODEL
GUARDS = ("script", "model")
YES, NO = ("1", "true", "yes", "on"), ("0", "false", "no", "off")


class SettingsError(ValueError):
    """A setting has a value Ducklet does not know. The message names the setting and the allowed values."""


def environment() -> Mapping[str, str]:
    return os.environ


def env_key(name: str) -> str:
    """A service's key from the environment, or ""."""
    return os.environ.get(name, "").strip()


def keep_alive() -> bool:
    """Connections to the services stay open between requests (pool.py)."""
    return os.environ.get("DUCKLET_KEEP_ALIVE", "").strip().lower() not in NO


def read_env(path: Path) -> dict[str, str]:
    """KEY=value lines of a .env file. Lines that are not KEY=value are skipped, never shown. A file that is there
    and cannot be read is reported: without the report it would look like a missing key."""
    out: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return out
    except (OSError, UnicodeDecodeError) as exc:
        warn("env_unreadable", exc, file=path.name)
        return out
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.removeprefix("export ").strip()
        if key.replace("_", "").isalnum():
            out[key] = value.strip().strip("'\"")
    return out


@dataclass(frozen=True)
class Settings:
    """What this run works with. Never changed in place: a change of service makes a new one, so a request that is
    being answered keeps the settings it started with."""

    root: Path
    state_dir: Path
    lessons_dir: Path
    env_file: Path
    llm: str = "mock"  # one of SERVICES (a real model) or "mock" (built-in rules, no key)
    api_key: str = ""  # the key typed on the Settings page; for Gemini the environment is the fallback
    base_url: str = ""  # the service's address (OpenAI-compatible and Anthropic)
    system_prefix: str = ""  # put before every system prompt (OpenAI-compatible)
    model: str = DEFAULT_MODEL
    fast_model: str = DEFAULT_FAST_MODEL
    check_model: str = DEFAULT_CHECK_MODEL
    auditor_model: str = DEFAULT_AUDITOR_MODEL
    voice_model: str = DEFAULT_VOICE_MODEL
    ears_model: str = DEFAULT_EARS_MODEL
    eleven_voice_model: str = DEFAULT_ELEVEN_VOICE_MODEL
    eleven_ears_model: str = DEFAULT_ELEVEN_EARS_MODEL
    thinking: str = "low"
    guard: str = "script"  # the leak check on the friend's lines: "script" (key-word rule) or "model" (brain.py)
    record_dir: Path | None = None  # write every model answer here
    replay_dir: Path | None = None  # answer only from here: no key, no network
    max_turns: int = MAX_TURNS
    trace: bool = False  # write every step of a conversation to traces/ in the state folder (trace.py)
    trace_text: bool = False  # with `trace`: also what was said and drafted
    max_calls_per_day: int = 0  # requests to model and voice services; 0 is no cap
    keep_days: int = 0  # recorded voices, traces and review audio older than this are removed; 0 keeps all

    @property
    def uses_model(self) -> bool:
        return self.llm in SERVICES

    @property
    def answer_seconds(self) -> float:
        """How long one request of the learner may take. A model on this computer or network is given more."""
        return LONG_SECONDS if self.llm == "openai" and self.base_url.startswith("http://") else ANSWER_SECONDS

    def gemini_key(self) -> str:
        return (self.api_key if self.llm == "gemini" else "") or env_key("GEMINI_API_KEY")

    def key_set(self) -> bool:
        """Can the chosen service be called? A local OpenAI-compatible server and the claude program need no key."""
        if self.llm == "gemini":
            return bool(self.gemini_key())
        return self.llm in ("openai", "claude-cli") or bool(self.api_key)

    def has_voice(self) -> bool:
        """Speaking and hearing use Gemini's speech models, so they need the Gemini service."""
        return self.llm == "gemini" and bool(self.gemini_key())


class _Reader:
    """Settings by name, each checked as it is read."""

    def __init__(self, env: Mapping[str, str]) -> None:
        self.env = env

    def text(self, name: str, default: str = "") -> str:
        return (self.env.get(name) or default).strip()

    def one_of(self, name: str, allowed: tuple[str, ...], default: str) -> str:
        value = self.text(name).lower() or default
        if value not in allowed:
            raise SettingsError(f"{name} is {value!r}. It can be: {', '.join(allowed)}.")
        return value

    def flag(self, name: str, default: bool = False, also: str = "") -> bool:
        value = self.text(name).lower()
        if value and value not in YES + NO:
            raise SettingsError(f"{name} is {value!r}. It can be: 1 or 0{also and ', or ' + also}.")
        return value in YES if value else default

    def count(self, name: str) -> int:
        value = self.text(name) or "0"
        if not value.isascii() or not value.isdecimal() or len(value) > 9:
            raise SettingsError(f"{name} is {value!r}. It can be: a whole number, 0 to turn it off.")
        return int(value)

    def folder(self, name: str) -> Path | None:
        value = self.text(name)
        return Path(value).expanduser() if value else None


def load_settings(root: Path | str | None = None, env: Mapping[str, str] | None = None) -> Settings:
    """Raises SettingsError when a setting has a value that is not allowed."""
    root = Path(root or os.getcwd()).resolve()
    env_file = root / ".env"
    if env is None:
        for k, v in read_env(env_file).items():
            os.environ.setdefault(k, v)
        env = dict(os.environ)
    get = _Reader(env)
    get.flag("DUCKLET_KEEP_ALIVE", True)  # read where connections are made (keep_alive); checked here
    llm = get.one_of("DUCKLET_LLM", (*SERVICES, "mock"), "gemini" if get.text("GEMINI_API_KEY") else "mock")
    usual = CLAUDE_MODEL if llm in CLAUDE else ""
    traced_text = get.text("DUCKLET_TRACE").lower() == "text"
    return Settings(
        root=root,
        state_dir=get.folder("DUCKLET_STATE") or root / ".ducklet",
        lessons_dir=get.folder("DUCKLET_LESSONS") or root / "lessons",
        env_file=env_file,
        llm=llm,
        model=get.text("DUCKLET_MODEL", usual or DEFAULT_MODEL),
        fast_model=get.text("DUCKLET_FAST_MODEL", usual or DEFAULT_FAST_MODEL),
        check_model=get.text("DUCKLET_CHECK_MODEL", usual or DEFAULT_CHECK_MODEL),
        auditor_model=get.text("DUCKLET_AUDITOR_MODEL", usual or DEFAULT_AUDITOR_MODEL),
        voice_model=get.text("DUCKLET_VOICE_MODEL", DEFAULT_VOICE_MODEL),
        ears_model=get.text("DUCKLET_EARS_MODEL", DEFAULT_EARS_MODEL),
        eleven_voice_model=get.text("DUCKLET_ELEVENLABS_VOICE_MODEL", DEFAULT_ELEVEN_VOICE_MODEL),
        eleven_ears_model=get.text("DUCKLET_ELEVENLABS_EARS_MODEL", DEFAULT_ELEVEN_EARS_MODEL),
        thinking=get.one_of("DUCKLET_THINKING", THINKING, "low"),
        guard=get.one_of("DUCKLET_GUARD", GUARDS, "script"),
        record_dir=get.folder("DUCKLET_RECORD"),
        replay_dir=get.folder("DUCKLET_REPLAY"),
        trace=traced_text or get.flag("DUCKLET_TRACE", also="text"),
        trace_text=traced_text,
        max_calls_per_day=get.count("DUCKLET_MAX_CALLS_PER_DAY"),
        keep_days=get.count("DUCKLET_KEEP_DAYS"),
    )
