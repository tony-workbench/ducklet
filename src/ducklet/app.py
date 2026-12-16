"""What the page can ask for: the API under /api/v1/, as plain functions on one `App`. web.py only does HTTP.

Every function returns `(status, body)`. A ValueError's words are what the page shows.
"""

from __future__ import annotations

import threading
from pathlib import Path

from . import session, voice
from .aiservice import AIService
from .brain import Brain, MockBrain, make_brain
from .codeapp import EXPLAINED, CodeApp, explained_copies, listed
from .coding import is_code_lesson
from .config import FRIENDS, Settings
from .elevenlabs import ElevenLabs
from .feedback import Feedback
from .lessons import find_lesson, list_lessons
from .llm import ModelError, Transport
from .partners import Partners
from .store import Store
from .trace import Tracer
from .voicestream import Voices

NOT_FOUND = (404, {"error": "Not found."})
FRIEND_NAMES = {key: {"name": f["name"], "tagline": f["tagline"], "hello": f["hello"]} for key, f in FRIENDS.items()}  # what the page needs: no voice ids, no personas


class App(CodeApp):
    def __init__(self, settings: Settings, brain: Brain | None = None, transport: Transport | None = None):
        self.settings = settings
        self.store = Store(settings.state_dir)
        self._brain, self._transport = brain, transport
        self.lock = threading.Lock()          # one turn at a time: a session is read, changed and saved
        self.results_file = settings.root / "results" / "leak-report.json"
        self.ai = AIService(settings.state_dir)
        self.ai.apply(settings)               # a service saved on the Settings page wins over the environment
        self.partners = Partners(settings.state_dir)  # ElevenLabs: optional, nothing happens without a key
        self.feedback = Feedback(settings.state_dir)  # lines the learner flagged as giving too much
        self.tracer = Tracer(settings, self._keys)    # off unless DUCKLET_TRACE=1
        self.voices = Voices(Path(settings.state_dir) / "audio")  # the friend's voice played as it is made

    # the model, made on first use so a key saved on the page works without a restart ------------------------
    def transport(self) -> Transport:
        from .llm import make_transport

        return self._transport or make_transport(self.settings)

    def eleven(self) -> ElevenLabs | None:
        """ElevenLabs when the learner chose it as the voice service and a key is there, else None (Gemini)."""
        return ElevenLabs(self.partners.key("elevenlabs_key")) if self.partners.voice_service() == "elevenlabs" else None

    def can_talk(self) -> bool:
        return self.partners.voice_service() == "elevenlabs" or self.settings.has_voice()

    def has_service(self) -> bool:
        """An AI service is set, so a model can be asked."""
        return bool(self.settings.uses_model and self.settings.key_set())

    def brain(self) -> Brain:
        if self._brain is not None:
            return self._brain
        if not self.settings.uses_model or not (self.settings.key_set() or self.settings.replay_dir):
            return MockBrain()
        return make_brain(self.settings, self._transport)

    def _keys(self) -> list[str]:
        """Every key this app holds, so the trace can make sure none of them is ever written."""
        return [self.settings.api_key, self.settings.gemini_key(), self.partners.key("elevenlabs_key")]

    def _brain_for(self, state):
        return self.tracer.watch(state["id"], self.brain())

    # lessons ------------------------------------------------------------------------------------------------
    def lessons(self) -> tuple[int, dict]:
        rows = []
        sessions, due = self.store.sessions(), self.store.due_cards()  # read once, not once per lesson
        every = list_lessons(self.settings.lessons_dir)
        shown = listed(every)
        copies = explained_copies(every)
        for lesson in shown:
            row = {"id": f"{lesson.set}/{lesson.id}", "set": lesson.set, "title": lesson.title,
                   "points": len(lesson.points), **self.store.lesson_progress(lesson, sessions=sessions, due=due)}
            # the cards of a problem belong to the learner's explained copies of it: review the one with most due
            mine = [(self.store.lesson_progress(c, sessions=sessions, due=due), c) for c in copies.get(row["id"], [])]
            mine = [m for m in mine if m[0]["due"]]
            if mine:
                progress, copy = max(mine, key=lambda m: m[0]["due"])
                row.update(due=sum(m[0]["due"] for m in mine), review=f"{copy.set}/{copy.id}")
            rows.append(row)
        prefs = self.store.settings()
        return 200, {"lessons": rows, **self.code_extras(shown, every), "due": len(self.store.due_cards()), "friend": prefs["friend"],
                     "voice": prefs["voice"], "friends": FRIEND_NAMES, "service": self.settings.llm if self.has_service() else "none",
                     "can_talk": self.can_talk()}

    # sessions -----------------------------------------------------------------------------------------------
    def _load(self, sid):
        """A session and its lesson, or nothing when the lesson has gone or its points changed since."""
        state = self.store.session(sid)
        lesson = find_lesson(self.settings.lessons_dir, str(state.get("lesson", ""))) if isinstance(state, dict) else None
        if not lesson or not set(state.get("points") or {}) <= {p["id"] for p in lesson.points}:
            return None, None
        return state, lesson

    def start(self, body: dict) -> tuple[int, dict]:
        lesson = find_lesson(self.settings.lessons_dir, str(body.get("lesson", "")))
        if lesson is None:
            return 404, {"error": "That lesson does not exist."}
        if lesson.set != EXPLAINED and is_code_lesson(lesson):  # its session would show the reference solution
            return 409, {"error": "Write it and make the tests pass first, then explain your own code."}
        friend = body.get("friend")
        friend = friend if isinstance(friend, str) and friend in FRIENDS else (self.store.settings()["friend"] or "mia")
        review = self.store.lesson_progress(lesson)["due_points"] if body.get("review") else None
        if body.get("review") and not review:
            return 409, {"error": "Nothing in this lesson is due for review yet."}
        # Chinese needs a model: the built-in rules judge, ask and check in English only
        lang = self.store.settings()["speak"] if getattr(self.brain(), "any_language", False) else "en"
        state = session.new_state(lesson, friend, review, lang=lang)
        state["max_turns"] = self.settings.max_turns
        state["vary"] = True  # a session of the app: a fixed line is never said twice in a row (session.AGAIN)
        self.store.save_session(state)
        self._warm_openers(state)
        return 200, session.view(state, lesson)

    def get(self, sid: str) -> tuple[int, dict]:
        state, lesson = self._load(sid)
        return (200, self._with_cards(state, lesson)) if state else NOT_FOUND

    def say(self, sid: str, body: dict) -> tuple[int, dict]:
        text = str(body.get("text", "")).strip()
        if not text:
            return 400, {"error": "Say or type something first."}
        with self.lock:
            state, lesson = self._load(sid)
            if state is None:
                return NOT_FOUND
            if state["done"]:
                return 409, {"error": "This session is over."}
            if state.get("pending"):
                return 409, {"error": "The friend is still answering your last message."}
            try:
                self._turn(state, lesson, text, body)
            except ModelError:
                # the friend asks for it again instead of an error; nothing is counted or saved, the words stay in the box
                state, lesson = self._load(sid)
                return 200, {**session.view(state, lesson), "line": session.lost(state), "again": True}
            return 200, self._save_turn(state, lesson)

    def _turn(self, state, lesson, text, body):
        session.hear(state, lesson, text, self._brain_for(state), body.get("spoken"))
        if not body.get("two_step"):  # the page asks for the two halves separately to show the map sooner
            session.reply(state, lesson, self._brain_for(state))

    def reply(self, sid: str) -> tuple[int, dict]:
        """The second half of a two-step turn: the friend's line."""
        with self.lock:
            state, lesson = self._load(sid)
            if state is None:
                return NOT_FOUND
            if state.get("pending"):
                session.reply(state, lesson, self._brain_for(state))  # a failed model call ends in the friend's fixed line
            return 200, self._save_turn(state, lesson)

    def _save_turn(self, state, lesson):
        if state["done"] and "cards_made" not in state:
            state["cards_made"] = [c["id"] for c in self.store.add_cards(state, lesson)]
        self.store.save_session(state)
        self.tracer.step(state)
        self.tracer.end(state)
        return self._with_cards(state, lesson)

    def finish(self, sid: str) -> tuple[int, dict]:
        with self.lock:
            state, lesson = self._load(sid)
            if state is None:
                return NOT_FOUND
            if not state["done"]:
                state.pop("pending", None)
                session.finish(state)
                state["cards_made"] = [c["id"] for c in self.store.add_cards(state, lesson)]
                self.store.save_session(state)
                self.tracer.end(state)
            return 200, self._with_cards(state, lesson)

    def flag(self, sid: str, body: dict) -> tuple[int, dict]:
        """"That gave too much": flags a line of the friend, named by its place in the session's log, or takes
        the flag away (feedback.py). Returns the session's flagged lines."""
        state, _ = self._load(sid)
        if state is None:
            return NOT_FOUND
        if self.feedback.toggle(state, body.get("index")) is None:
            return 400, {"error": "That is not a line of your friend."}
        return 200, {"flagged": self.feedback.flagged(sid)}

    def _with_cards(self, state, lesson):
        out = session.view(state, lesson)
        out["flagged"] = self.feedback.flagged(state["id"])
        out["code_attempt"] = self.code_attempt_for(state)
        if state["done"]:
            made = set(state.get("cards_made", []))
            out["cards"] = [c for c in self.store.cards() if c["id"] in made]
        return out

    # cards --------------------------------------------------------------------------------------------------
    def cards(self, due_only: bool) -> tuple[int, dict]:
        return 200, {"cards": self.store.due_cards() if due_only else self.store.cards()}

    def grade(self, cid: str, body: dict) -> tuple[int, dict]:
        if not isinstance(body.get("knew"), bool):
            return 400, {"error": "Choose whether you knew this card."}
        if "due" in body and type(body["due"]) not in (int, float):
            return 400, {"error": "Reload to get the current card."}
        try:
            card = self.store.grade_card(cid, body["knew"], expected_due=body.get("due"))
        except ValueError as exc:
            return 409, {"error": str(exc)}
        return (200, {"card": card}) if card else NOT_FOUND

    def decline(self, cid: str) -> tuple[int, dict]:
        return (200, {"declined": cid}) if self.store.decline_card(cid) else NOT_FOUND

    # settings -----------------------------------------------------------------------------------------------
    def get_settings(self) -> tuple[int, dict]:
        return 200, {**self.store.settings(), "friends": FRIEND_NAMES, "ai": self.ai.public_settings(),
                     "partners": self.partners.public(), "can_talk": self.can_talk()}

    def save_settings(self, body: dict) -> tuple[int, dict]:
        """Friend, voice, the friend's language (`speak`), and the AI service fields when the form sends them (saved as they are, like the
        form they come from; "Check Connection & Save" then calls check). `partners` holds the voice service's
        fields."""
        if isinstance(body.get("partners"), dict):
            try:
                self.partners.update(body["partners"])
            except ValueError as exc:
                return 400, {"error": str(exc)}
        if isinstance(body.get("ai"), dict):
            try:
                self.ai.update_settings(body["ai"])
            except ValueError as exc:
                return 400, {"error": str(exc)}
            self.ai.apply(self.settings)
            self._coding_obj = None  # the write step's friend and judge use the new service from the next press
        self.store.save_settings(body.get("friend"), body.get("voice"), body.get("speak"))
        return self.get_settings()

    def check_ai(self) -> tuple[int, dict]:
        from .llm import make_model

        result = self.ai.check_connection(self.settings, make_model)
        if result["ok"]:
            result["models"] = self.ai.list_models().get("models", [])
        return 200, result

    def check_partner(self, name: str) -> tuple[int, dict]:
        """One small request with the saved key, so the page can say whether the key works."""
        if name != "elevenlabs":
            return NOT_FOUND
        try:
            ElevenLabs(self.partners.key("elevenlabs_key")).check()
            missing = [FRIENDS[f]["name"] for f in FRIENDS if f not in self.partners.voices()]
            return 200, {"ok": True, "note": f"No ElevenLabs voice yet for {', '.join(missing)}." if missing else ""}
        except ModelError as exc:
            return 200, {"ok": False, "error": str(exc)}

    # voice --------------------------------------------------------------------------------------------------
    def speak(self, body: dict) -> tuple[int, bytes | dict]:
        text = str(body.get("text", "")).strip()
        if not text:
            return 400, {"error": "Nothing to say."}
        if not self.can_talk():
            return 409, {"error": "The voice needs the Gemini service or ElevenLabs (Settings)."}
        friend = body.get("friend") if body.get("friend") in FRIENDS else "mia"
        try:
            eleven = self.eleven()
            if eleven is None:
                return 200, voice.speak(self.settings, self.transport(), text, friend)
            voice_id = self.partners.voices().get(friend)
            if not voice_id:
                return 404, {"error": f"{FRIENDS[friend]['name']} has no ElevenLabs voice yet. Run scripts/design_voices.py."}
            return 200, voice.speak_elevenlabs(self.settings, eleven, voice_id, text, str(body.get("mood", "")))
        except ModelError as exc:
            return 502, {"error": f"The voice did not answer ({exc})."}

    def speak_stream(self, body: dict) -> tuple[int, dict]:
        """`{"url"}`: where the page plays the line while ElevenLabs is still making it (voicestream.py), or
        `{"url": null}` when the voice is not ElevenLabs; the page then asks `speak`, which says why not."""
        text = str(body.get("text", "")).strip()
        if not text:
            return 400, {"error": "Nothing to say."}
        friend = body.get("friend") if body.get("friend") in FRIENDS else "mia"
        ticket = self._voice_ticket(friend, text, str(body.get("mood", "")))
        return 200, {"url": f"api/v1/voice/{ticket}" if ticket else None}

    def _voice_ticket(self, friend: str, text: str, mood: str) -> str | None:
        from .elevenlabs import tagged

        eleven = self.eleven()
        voice_id = self.partners.voices().get(friend) if eleven is not None else None
        if not voice_id:
            return None
        model = self.settings.eleven_voice_model
        said = tagged(" ".join(text.split())[:600], mood, model)
        return self.voices.start(f"elevenlabs|{model}|{voice_id}|{said}", lambda: eleven.stream(voice_id, said, model))

    def _warm_openers(self, state) -> None:
        """The friend's fixed "got it" openers and "let me think" lines are made when a session starts, so the
        one a turn needs plays at once."""
        if state.get("lang", "en") != "en":
            return
        try:
            for text in session.GOT_IT.get(state["friend"], []):
                self._voice_ticket(state["friend"], text, "gotit")
            for text in session.THINK_ALOUD:
                self._voice_ticket(state["friend"], text, "thinking")
        except Exception:  # noqa: BLE001 - a voice made late is still made; the session never waits for it
            pass

    def transcribe(self, audio: bytes, mime: str, sid: str = "") -> tuple[int, dict]:
        """`{"text", "words"}`: the words of a recording, and their timings when the voice service gives them
        (voice.py). `sid` names the session, so the lesson's terms can be given to the service as likely words.
        With "Clean up background noise" on, ElevenLabs takes the noise out first."""
        if not self.can_talk():
            return 409, {"error": "Talking needs the Gemini service or ElevenLabs (Settings). You can type instead."}
        try:
            eleven = self.eleven()
            terms = []
            if eleven is not None and sid:
                _, lesson = self._load(sid)
                terms = [t for p in lesson.points for t in p["terms"]] if lesson else []
            return 200, voice.transcribe_timed(self.settings, None if eleven else self.transport(), audio, mime, eleven, terms,
                                               clean=eleven is not None and self.partners.cleans_noise())
        except ValueError as exc:
            return 400, {"error": str(exc)}
        except ModelError as exc:
            return 502, {"error": f"Could not hear that ({exc}). Try again or type."}

    # results ------------------------------------------------------------------------------------------------
    def results(self) -> tuple[int, dict]:
        """First the learner's own measure (coding.learned_later): practice problems solved on their own, right after
        a problem and days later. Then the leak test (scripts/leak_eval.py): how often the friend gave the solution
        away while the learner wrote, with its prompt only and with Ducklet's checks. The refused drafts are left out."""
        import json

        from .coding import due_practice, learned_later

        learning = learned_later(due_practice(self.coding().attempts(), list_lessons(self.settings.lessons_dir),
                                              explained=self._explained()))
        try:
            report = json.loads(self.results_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return 200, {"cases": 0, "rows": [], "learning": learning}
        for row in report.get("rows", []):
            row.get("ducklet", {}).pop("held", None)
        return 200, report | {"learning": learning}
