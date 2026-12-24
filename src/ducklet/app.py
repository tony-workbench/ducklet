"""What the page can ask for: the API under /api/v1/, as plain functions on one `App`. routes.py lists them and
checks what the page sends; web.py only does HTTP.

Every function returns `(status, body)`; an error is made with errors.py. Two requests about one session wait for
each other; requests about different sessions never do, also while a model is asked.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from . import providers, session
from .aiservice import AIService
from .brain import Brain, MockBrain, make_brain
from .calls import Budget, budget_now, within
from .codeapp import EXPLAINED, CodeApp, explained_copies, listed
from .coding import due_practice, is_code_lesson, learned_later
from .config import FRIENDS, Settings
from .elevenlabs import ElevenLabs
from .errors import Answer, fail, not_found, trouble
from .feedback import Feedback
from .lessons import Lesson, find_lesson, list_lessons
from .limits import MAX_MESSAGE
from .llm import ModelError, Transport, daily_cap, make_model
from .locks import Locks
from .log import warn
from .pool import POOL
from .sessionview import CARD_SHOWN, only, report_shown
from .state import LessonId, SessionId
from .store import Store
from .trace import Tracer
from .voice_settings import VoiceSettings
from .voiceapp import VoiceApp
from .voicestream import Voices

FRIEND_NAMES = {
    key: {"name": f["name"], "tagline": f["tagline"], "hello": f["hello"]} for key, f in FRIENDS.items()
}  # what the page needs: no voice ids, no personas
SERVICE_NAMES = {"gemini": "Gemini", "anthropic": "Anthropic", "openai": "The AI service", "claude-cli": "Claude"}
REQUESTS_KEPT = 8  # ids of the last messages of a session, to know one that is sent again


class App(VoiceApp, CodeApp):
    def __init__(self, settings: Settings, brain: Brain | None = None, transport: Transport | None = None) -> None:
        self._started_with = settings
        self.store = Store(settings.state_dir)
        self._brain, self._transport = brain, transport
        self._turns = Locks()  # one turn at a time in a session: it is read, changed and saved
        self._running: dict[str, Budget] = {}  # the request a session is busy with, so `finish` can end it
        self._unheard: dict[str, dict[str, Answer]] = {}  # session -> request id -> its answer when no model judged it
        self._saving = threading.Lock()
        self.results_file = settings.root / "results" / "claude" / "leak-report.json"
        self.ai = AIService(settings.state_dir)
        self.settings = self.ai.apply(settings)  # a service saved on the Settings page wins over the environment
        self.voice_settings = VoiceSettings(settings.state_dir)  # nothing happens without a key
        self.feedback = Feedback(settings.state_dir)  # lines the learner flagged as giving too much
        self.tracer = Tracer(settings, self._keys)  # off unless DUCKLET_TRACE=1
        self.voices = Voices(Path(settings.state_dir) / "audio")  # the friend's voice played as it is made

    # the model ------------------------------------------------------------------------------------------------
    def has_service(self) -> bool:
        """An AI service is set, so a model can be asked."""
        return bool(self.settings.uses_model and self.settings.key_set())

    def missing_key(self) -> Answer | None:
        """An error when the chosen service has no key. It is never replaced by the built-in rules unasked."""
        s = self.settings
        if self._brain is not None or self._transport is not None or s.replay_dir or s.key_set() or not s.uses_model:
            return None
        return fail(
            409, f"{SERVICE_NAMES[s.llm]} has no key yet. Paste one in Settings, or turn AI off there.", "no_key"
        )

    def brain(self) -> Brain:
        if self._brain is not None:
            return self._brain
        if not self.settings.uses_model:
            return MockBrain()
        return make_brain(self.settings, self._transport)

    def _warm_connection(self) -> None:
        """Opens a connection to the service ahead of the first message."""
        if self.settings.llm == "claude-cli":
            return  # the program makes its own
        if self._brain is None and self._transport is None and self.has_service() and not self.settings.replay_dir:
            homes = {"gemini": providers.GEMINI, "anthropic": providers.ANTHROPIC, "openai": providers.OPENAI}
            POOL.warm((self.settings.llm == "openai" and self.settings.base_url) or homes[self.settings.llm])

    def _keys(self) -> list[str]:
        """Every key this app holds, so the trace can make sure none of them is ever written."""
        return [self.settings.api_key, self.settings.gemini_key(), self.voice_settings.key("elevenlabs_key")]

    # lessons ------------------------------------------------------------------------------------------------
    def lessons(self) -> Answer:
        sessions, due = self.store.sessions(), self.store.due_cards()  # read once, not once per lesson
        every = list_lessons(self.settings.lessons_dir)
        shown = listed(every)
        copies = explained_copies(every)
        rows = []
        for lesson in shown:
            row = {
                "id": f"{lesson.set}/{lesson.id}",
                "set": lesson.set,
                "title": lesson.title,
                "points": len(lesson.points),
                **self.store.lesson_progress(lesson, sessions=sessions, due=due),
            }
            # the cards of a problem belong to the learner's explained copies of it: review the one with most due
            mine = [(self.store.lesson_progress(c, sessions=sessions, due=due), c) for c in copies.get(row["id"], [])]
            mine = [m for m in mine if m[0]["due"]]
            if mine:
                copy = max(mine, key=lambda m: m[0]["due"])[1]
                row.update(due=sum(m[0]["due"] for m in mine), review=f"{copy.set}/{copy.id}")
            rows.append(row)
        prefs = self.store.settings()
        return 200, {
            "lessons": rows,
            **self.code_extras(shown, every),
            "due": len(due),
            "friend": prefs["friend"],
            "voice": prefs["voice"],
            "friends": FRIEND_NAMES,
            "service": self.settings.llm if self.has_service() else "none",
            "can_talk": self.can_talk(),
            "trace": self.tracer.on,
            "damaged": self.store.damaged(),
        }

    # sessions -----------------------------------------------------------------------------------------------
    def _load(self, sid: SessionId) -> tuple[dict, Lesson] | tuple[None, None]:
        """A session and its lesson, or nothing when the lesson has gone or its points changed since."""
        state = self.store.session(sid)
        lesson = find_lesson(self.settings.lessons_dir, state["lesson"]) if state else None
        if state is None or lesson is None or not set(state["points"]) <= {p["id"] for p in lesson.points}:
            return None, None
        return state, lesson

    @contextmanager
    def _turn_of(self, sid: SessionId) -> Iterator[None]:
        """The session is this request's alone. Its model calls share one budget, which `finish` can stop."""
        self.tracer.received(sid)
        with self._turns.hold(sid), within(budget_now() or Budget(self.settings.answer_seconds)) as budget:
            self._running[sid] = budget
            try:
                yield
            finally:
                self._running.pop(sid, None)

    def start(self, body: dict) -> Answer:
        lesson = find_lesson(self.settings.lessons_dir, LessonId(str(body.get("lesson", ""))))
        if lesson is None:
            return fail(404, "That lesson does not exist.")
        if lesson.set != EXPLAINED and is_code_lesson(lesson):  # its session would show the reference solution
            return fail(409, "Write it and make the tests pass first, then explain your own code.", "not_passed")
        missing = self.missing_key()
        if missing:
            return missing
        prefs = self.store.settings()
        friend = body.get("friend")
        friend = friend if isinstance(friend, str) and friend in FRIENDS else (prefs["friend"] or "mia")
        review = self.store.lesson_progress(lesson)["due_points"] if body.get("review") else None
        if body.get("review") and not review:
            return fail(409, "Nothing in this lesson is due for review yet.", "nothing_due")
        # Chinese needs a model: the built-in rules judge, ask and check in English only
        lang = prefs["speak"] if getattr(self.brain(), "any_language", False) else "en"
        state = dict(session.new_state(lesson, friend, review, lang=lang))
        state["max_turns"] = self.settings.max_turns
        state["vary"] = True  # a session of the app: a fixed line is never said twice in a row (session.AGAIN)
        self.store.save_session(state)
        self._warm_connection()
        self._warm_openers(state)
        return 200, session.view(state, lesson)

    def get(self, sid: SessionId) -> Answer:
        state, lesson = self._load(sid)
        return (200, self._with_cards(state, lesson)) if state and lesson else not_found()

    def say(self, sid: SessionId, body: dict) -> Answer:
        """A message of the learner. With `two_step` only its first half: the page asks for the friend's line on its
        own (`reply`), to show the map sooner. A `request_id` that was already answered changes nothing, and one that
        waited here while the same one failed gets that answer: only a request made after it is judged anew."""
        text = " ".join(str(body.get("text", "")).split())
        if not text:
            return fail(400, "Say or type something first.")
        if len(text) > MAX_MESSAGE:
            return fail(400, f"That is too long: up to {MAX_MESSAGE:,} characters.", "too_long")
        request_id = str(body.get("request_id") or "")
        unheard = self._unheard.setdefault(sid, {})  # held here too: it may be dropped while this request waits
        failed_before = unheard.get(request_id)
        with self._turn_of(sid):
            failed = unheard.get(request_id)
            if failed is not None and failed is not failed_before:
                return failed
            state, lesson = self._load(sid)
            if state is None or lesson is None:
                self._unheard.pop(sid, None)
                return not_found()
            if request_id and request_id in state.get("requests", []):
                return 200, self._with_cards(state, lesson)
            if state["done"]:
                return fail(409, "This session is over.", "session_over")
            if state.get("pending"):
                return fail(409, "The friend is still answering your last message.", "busy")
            missing = self.missing_key()
            if missing:
                return missing
            if request_id:
                state["requests"] = [*state.get("requests", []), request_id][-REQUESTS_KEPT:]
            try:
                with self.tracer.stage(sid, "hear"):
                    session.hear(state, lesson, text, self.brain(), body.get("spoken"))
            except ModelError as exc:
                answer = self._not_heard(sid, exc)
                if request_id:
                    unheard.pop(request_id, None)
                    unheard[request_id] = answer
                    for old in list(unheard)[:-REQUESTS_KEPT]:
                        del unheard[old]
                return answer
            if not body.get("two_step"):
                with self.tracer.stage(sid, "reply"):
                    session.reply(state, lesson, self.brain())
            return 200, self._save_turn(state, lesson)

    def _not_heard(self, sid: SessionId, exc: ModelError) -> Answer:
        """The friend asks for the message again. The turn does not count and the words stay in the box; only why it
        failed is kept."""
        warn(exc.code, exc, session=sid, task="hear")
        state, lesson = self._load(sid)
        if state is None or lesson is None:
            return not_found()
        self.tracer.failed(state, exc.code)
        session.note_failure(state, exc)
        self.store.save_session(state)
        return 200, {**session.view(state, lesson), "line": session.lost(state), "again": True, "trouble": trouble(exc)}

    def reply(self, sid: SessionId) -> Answer:
        """The second half of a two-step turn: the friend's line. A failed model call ends in one of their fixed
        lines."""
        with self._turn_of(sid):
            state, lesson = self._load(sid)
            if state is None or lesson is None:
                return not_found()
            if not state.get("pending"):
                return 200, self._with_cards(state, lesson)
            missing = self.missing_key()
            if missing:
                return missing
            with self.tracer.stage(sid, "reply"):
                session.reply(state, lesson, self.brain())
            return 200, self._save_turn(state, lesson)

    def _save_turn(self, state: dict, lesson: Lesson, step: bool = True) -> dict:
        self._unheard.pop(state["id"], None)  # a failure is forgotten once the session goes on, or is over
        if state["done"] and "cards_made" not in state:
            state["cards_made"] = [c["id"] for c in self.store.add_cards(state, lesson)]
        self.store.save_session(state)
        if step:
            self.tracer.step(state)
        self.tracer.end(state)
        return self._with_cards(state, lesson)

    def finish(self, sid: SessionId) -> Answer:
        running = self._running.get(sid)
        if running:
            running.stop()  # the learner does not wait for a line they no longer want
        with self._turn_of(sid):
            state, lesson = self._load(sid)
            if state is None or lesson is None:
                return not_found()
            if state["done"]:
                return 200, self._with_cards(state, lesson)
            if state.pop("pending", None):
                self.tracer.step(state)
            session.finish(state)
            return 200, self._save_turn(state, lesson, step=False)

    def flag(self, sid: SessionId, body: dict) -> Answer:
        """ "That gave too much": flags a line of the friend, named by its place in the session's log, or takes
        the flag away (feedback.py). Returns the session's flagged lines."""
        state, _ = self._load(sid)
        if state is None:
            return not_found()
        if self.feedback.toggle(state, body.get("index")) is None:
            return fail(400, "That is not a line of your friend.")
        return 200, {"flagged": self.feedback.flagged(sid)}

    def seen(self, sid: SessionId, body: dict) -> Answer:
        """How long the page waited for the friend's line of a turn; kept only when tracing is on."""
        turn, ms = body.get("turn"), body.get("ms")
        if self.store.session(sid) is None:
            return not_found()
        if not isinstance(turn, int) or not isinstance(ms, int) or turn < 0 or not 0 <= ms <= 3_600_000:
            return fail(400, "That is not a measured turn.")
        self.tracer.seen(sid, turn, ms)
        return 200, {"ok": True}

    def _with_cards(self, state: dict, lesson: Lesson) -> dict:
        out = session.view(state, lesson)
        out["flagged"] = self.feedback.flagged(state["id"])
        out["requests"] = state.get("requests", [])  # so the page knows which of its messages were taken
        out["code_attempt"] = self.code_attempt_for(state)
        if state["done"]:
            made = set(state.get("cards_made", []))
            out["cards"] = [only(c, CARD_SHOWN) for c in self.store.cards() if c["id"] in made]
        return out

    # cards --------------------------------------------------------------------------------------------------
    def cards(self, due_only: bool) -> Answer:
        cards = self.store.due_cards() if due_only else self.store.cards()
        return 200, {"cards": [only(c, CARD_SHOWN) for c in cards]}

    def grade(self, cid: str, body: dict) -> Answer:
        if not isinstance(body.get("knew"), bool):
            return fail(400, "Choose whether you knew this card.")
        try:
            card = self.store.grade_card(cid, body["knew"], expected_due=body.get("due"))
        except ValueError as exc:
            return fail(409, str(exc), "card_changed")
        return (200, {"card": only(card, CARD_SHOWN)}) if card else not_found()

    def decline(self, cid: str) -> Answer:
        return (200, {"declined": cid}) if self.store.decline_card(cid) else not_found()

    # settings -----------------------------------------------------------------------------------------------
    def get_settings(self) -> Answer:
        return 200, {
            **self.store.settings(),
            "friends": FRIEND_NAMES,
            "ai": self.ai.public_settings(),
            "voice_settings": self.voice_settings.public(),
            "can_talk": self.can_talk(),
            "damaged": self.store.damaged(),
        }

    def save_settings(self, body: dict) -> Answer:
        """Friend, voice, the friend's language (`speak`), and the AI service (`ai`) and the voice service
        (`voice_settings`) when the form sends them. They are saved as they are, like the form they come from;
        "Check Connection & Save" then calls check."""
        try:
            with self._saving:
                for part, form in ((self.voice_settings, "voice_settings"), (self.ai, "ai")):
                    if body.get(form) is not None:
                        part.with_changes(body[form])  # both are looked at before either is saved
                if body.get("voice_settings") is not None:
                    self.voice_settings.update(body["voice_settings"])
                if body.get("ai") is not None:
                    self.ai.update_settings(body["ai"])
                    self.settings = self.ai.apply(self._started_with)
                    self._coding_obj = None  # the write step uses the new service from the next press
        except ValueError as exc:
            return fail(400, str(exc))
        self.store.save_settings(body.get("friend"), body.get("voice"), body.get("speak"))
        return self.get_settings()

    def check_ai(self) -> Answer:
        result = self.ai.check_connection(self.settings, make_model)
        if result["ok"]:
            result["models"] = self.ai.list_models().get("models", [])
        return 200, result

    def check_voice(self) -> Answer:
        """One small request with the saved key, so the page can say whether the key works."""
        try:
            ElevenLabs(self.voice_settings.key("elevenlabs_key"), cap=daily_cap(self.settings)).check()
        except ModelError as exc:
            warn(exc.code, exc, task="check")
            return 200, {"ok": False, "error": exc.words, "code": exc.code}
        have = self.voice_settings.voices()
        missing = [f["name"] for key, f in FRIENDS.items() if key not in have]
        return 200, {"ok": True, "note": f"No ElevenLabs voice yet for {', '.join(missing)}." if missing else ""}

    # results ------------------------------------------------------------------------------------------------
    def results(self) -> Answer:
        """First the learner's own measure (coding.learned_later): practice problems solved on their own, right after
        a problem and days later. Then the test of the help (scripts/leak_eval.py): how often a line told the learner
        what to do next and how often it wrote code for them, with the prompt only and with Ducklet's checks
        (sessionview.report_shown). `state` is `none` before the test was ever run and `unreadable` when its report is damaged."""
        attempts, lessons = self.coding().attempts(), list_lessons(self.settings.lessons_dir)
        learning = learned_later(due_practice(attempts, lessons, explained=self._explained()))
        empty = {"cases": 0, "rows": [], "learning": learning}
        try:
            report = json.loads(self.results_file.read_text(encoding="utf-8"))
            shown = report_shown(report)
        except FileNotFoundError:
            return 200, {**empty, "state": "none"}
        except (OSError, ValueError, AttributeError, TypeError) as exc:
            warn("report_unreadable", exc)
            return 200, {**empty, "state": "unreadable"}
        return 200, {**shown, "learning": learning, "state": "ok"}
