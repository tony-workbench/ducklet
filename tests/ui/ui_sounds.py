"""Cue sounds, the room tone, the friend's clips and listening reactions. A headless browser has no loudspeaker, so
nothing here is heard: the checks read what the page scheduled and showed."""

from __future__ import annotations

import base64
import json
from typing import TYPE_CHECKING, Any

from ui_code import solve
from ui_lessons import MAIN
from uikit import MURMURS, Place, Run, tone_wav, until, wait_for, wav

if TYPE_CHECKING:
    from playwright.sync_api import Page, Route

COUNT_CONTEXTS = """window.madeContexts = 0;
window.AudioContext = class extends window.AudioContext { constructor(...args) { super(...args); window.madeContexts += 1; } };"""
SPEAK_AND_PAUSE = [(0.4, False), (2.0, True), (1.5, False), (2.0, True), (1.5, False), (2.0, True), (2.5, False)]
SEG = ".seg[aria-label='Sounds'] button"
MARK = "document.querySelector('.s-friend .voice-mark')"
CLIP_ON = "[...document.querySelectorAll('body > .friend video.on')].map((v) => v.getAttribute('src')).join()"
GROUND = """async ([q, png]) => {
  const friend = document.querySelector(q), box = friend.parentElement;
  const f = friend.getBoundingClientRect(), c = box.getBoundingClientRect();
  const r = { left: Math.max(f.left, c.left), right: Math.min(f.right, c.right), top: Math.max(f.top, c.top) };
  r.height = Math.min(f.bottom, c.bottom) - r.top;
  const img = new Image();
  img.src = 'data:image/png;base64,' + png;
  await img.decode();
  const canvas = document.createElement('canvas');
  canvas.width = img.width; canvas.height = img.height;
  const paint = canvas.getContext('2d');
  paint.drawImage(img, 0, 0);
  const ratio = img.width / innerWidth, w = r.right - r.left;
  const at = (x, y) => [...paint.getImageData(Math.round(x * ratio), Math.round(y * ratio), 1, 1).data].slice(0, 3);
  const open = (x, y) => { const e = document.elementFromPoint(x, y); return e && !e.closest('.speech, .voice-mark, .say'); };
  const round = parseFloat(getComputedStyle(box).borderTopLeftRadius) >= box.clientWidth / 2 - 1;
  // in the round picture hair and hands pass over the sides while a clip plays: only its top is always ground
  const points = round ? [[r.left + w * 0.5, r.top + r.height * 0.06], [r.left + w * 0.28, r.top + r.height * 0.12]]
    : [0.04, 0.3].flatMap((share) => [[r.left + 4, r.top + r.height * share], [r.right - 4, r.top + r.height * share]]);
  return points.filter(([x, y]) => open(x, y)).map(([x, y]) => at(x, y)); }"""


def sound_state(page: Page) -> dict[str, Any]:
    return page.evaluate("import('./sounds.js').then((m) => m.soundState())")


def sound(page: Page, name: str) -> Any:
    return page.evaluate(
        """(name) => Promise.all([import('./sounds.js'), import('./voice-count.js')]).then(([m, v]) => ({
      chime: m.chime, end: m.endPhrase, voiceOn: () => v.voicePlays(true), voiceOff: () => v.voicePlays(false),
      roomOn: () => m.roomTone(true), roomOff: () => m.roomTone(false) })[name]())""",
        name,
    )


def pressed(page: Page) -> list[str]:
    return page.locator(f"{SEG}[aria-pressed=true]").all_inner_texts()


def lit(run: Run, selector: str) -> None:
    """The friend stands in a lit card: light behind the white of the sprite, never the dark page (the sprite would
    turn dark) and never a plain white box (the blending is off)."""
    page = run.page
    ground = page.evaluate(GROUND, [selector, base64.b64encode(page.screenshot()).decode()])
    assert ground, f"no point of {selector} shows its ground"
    assert not [colour for colour in ground if min(colour) < 120], f"{selector} stands in the dark: {ground}"
    assert not all(min(colour) >= 253 for colour in ground), f"{selector} stands in a white box: {ground}"


def check_cues(place: Place) -> None:
    run = place.run("sounds", COUNT_CONTEXTS)
    page = run.page
    run.go("settings")
    page.reload()  # as it is before any press
    page.wait_for_selector(SEG)
    assert pressed(page) == ["Cues"] and page.is_checked("#reactions")
    assert [sound(page, "chime"), sound(page, "end"), sound(page, "roomOn")] == [False, False, None]
    now = sound_state(page)
    assert not (now["touched"] or now["context"] or now["room"] or now["files"]), now
    assert page.evaluate("window.madeContexts") == 0, "an audio context was made before any press"
    # a press on the setting: the chime plays as a preview, and "Cues + room" starts the room tone
    page.click(f"{SEG} >> nth=2")
    now = sound_state(page)
    assert now["context"] and now["mode"] == "room" and now["room"] and 0 < now["roomLevel"] <= 0.05, now
    assert pressed(page) == ["Cues + room"] and page.evaluate("localStorage.getItem('ducklet.sounds')") == "room"
    page.wait_for_timeout(900)  # the preview rings out
    cues_take_turns(page, now["roomLevel"])
    page.click(f"{SEG} >> nth=0")
    assert sound(page, "chime") is False and sound_state(page)["mode"] == "off"
    assert page.evaluate("window.madeContexts") == 1, "one audio context for all cues"
    # both settings are kept by the browser
    page.click(f"{SEG} >> nth=2")
    page.uncheck("#reactions")
    page.reload()
    page.wait_for_selector(SEG)
    assert pressed(page) == ["Cues + room"] and not page.is_checked("#reactions")
    page.context.close()


def cues_take_turns(page: Page, room: float) -> None:
    """One cue at a time, and the friend's voice before all of them: the room tone drops under it, and an end phrase
    waits until it is over."""
    assert sound(page, "chime") is True and sound(page, "chime") is False, "a second chime over the first"
    assert sound(page, "end") is True, "the end phrase takes the place of a chime"
    page.wait_for_timeout(1300)
    sound(page, "voiceOn")
    under = sound_state(page)
    assert under["voices"] == 1 and under["roomLevel"] < room / 2, under
    assert [sound(page, "chime"), sound(page, "end")] == [False, False]
    sound(page, "voiceOff")
    assert sound_state(page)["roomLevel"] == room
    assert sound(page, "chime") is False, "the waiting end phrase did not play when the voice ended"
    sound(page, "roomOff")
    assert sound_state(page)["roomLevel"] == 0
    page.wait_for_timeout(1300)


def check_sound_files(place: Place) -> None:
    """A sound file that decodes is played, one that does not is left out and the page makes its sound."""
    noise = wav([(((n * 7919) % 2000) / 1000 - 1) * 0.3 for n in range(16000)])
    served = {
        "sounds.json": (b'["chime", "end", "room", "other"]', "application/json"),
        "chime.mp3": (tone_wav(0.4), "audio/wav"),
        "end.mp3": (b"not a sound", "audio/mpeg"),
        "room.mp3": (noise, "audio/wav"),
    }
    asked: list[str] = []

    def stand_in(route: Route) -> None:
        name = route.request.url.rsplit("/", 1)[-1]
        asked.append(name)
        body, kind = served.get(name, (b"", "text/plain"))
        route.fulfill(status=200 if name in served else 404, body=body, content_type=kind)

    run = place.run("sound-files")
    page = run.page
    run.allowed.append("Unable to decode audio data")
    page.route("**/assets/sounds/*", stand_in)
    run.go("settings")
    page.reload()
    page.wait_for_selector(SEG)
    assert asked == [], "a sound file was asked for before any press"
    page.click(f"{SEG} >> nth=2")
    sound(page, "roomOn")
    assert until(page, lambda: sound_state(page)["roomFromFile"]), sound_state(page)
    now = sound_state(page)
    assert now["files"] == ["chime", "room"] and 0 < now["roomLevel"] <= 0.05, now
    assert sorted(asked) == ["chime.mp3", "end.mp3", "room.mp3", "sounds.json"], asked  # never a name off the list
    page.wait_for_timeout(900)
    cues_take_turns(page, now["roomLevel"])
    page.context.close()


def check_clips(run: Run) -> None:
    """Thinking clips take turns for as long as the friend thinks and stop when the mood changes; talking clips play
    for as long as the voice does."""
    page = run.page
    run.go("home")
    page.evaluate("""async () => {
      const { createFriend } = await import('./friend.js');
      const friend = createFriend('mia');
      friend.el.style.width = '180px';
      document.body.append(friend.el);
      window.testFriend = friend;
      friend.setMood('thinking'); }""")
    wait_for(page, CLIP_ON + " === 'assets/mia/thinking.mp4'")
    wait_for(page, CLIP_ON + " === 'assets/mia/thinking2.mp4'")  # a long wait: the second clip takes over
    page.evaluate("window.testFriend.setMood('listening')")  # the answer came in the middle of a clip
    wait_for(page, CLIP_ON + " === ''", timeout=2)
    page.evaluate(
        """(sound) => { window.testFriend.setMood('curious');
      window.testFriend.say(new Blob([Uint8Array.from(atob(sound), (c) => c.charCodeAt(0))], { type: 'audio/wav' }), 'curious'); }""",
        base64.b64encode(tone_wav(9)).decode(),
    )
    talking = CLIP_ON + ".startsWith('assets/mia/talk-curious')"
    wait_for(page, talking)
    first = page.evaluate(CLIP_ON)
    # the voice is longer than one clip: a different talking clip follows, not the same one again
    wait_for(page, f"{talking} && {CLIP_ON} !== {json.dumps(first)}")
    wait_for(page, CLIP_ON + " === ''", timeout=18)  # the voice has ended: back to the sprite
    page.evaluate("() => { window.testFriend.destroy(); window.testFriend.el.remove(); }")


def check_stalled_voice(run: Run) -> None:
    """A clip that stops moving is given up after 4 s, on a clock of this check, so a slow computer changes nothing.
    (A spoken line gets 30 s: friend-voice.js.)"""
    ms = run.page.evaluate("""async () => {
      const { watchProgress } = await import('./friend-clips.js');
      const { setInterval } = window;
      let now = 0;
      let look = null;
      let given = 0;
      performance.now = () => now;
      window.setInterval = (work, every) => { look = () => { now += every; work(); }; return 0; };
      try {
        watchProgress({ currentTime: 1 }, () => { given = now; });
        while (!given && now < 60000) look();
      } finally {
        window.setInterval = setInterval;
        delete performance.now;
      }
      return given; }""")
    assert 4000 <= ms <= 4500, f"a stuck clip is given up after {ms} ms"


def check_listening(place: Place, microphone: str) -> None:
    """The mark beside the friend follows the voice; while the learner holds the button over speech and pauses, the
    friend reacts to the first and the third pause, never to the second, which comes too soon."""
    run = place.run("listening", microphone)
    page = run.page
    murmured: list[str] = []
    page.on(
        "request",
        lambda r: murmured.append((r.post_data_json or {}).get("text", "")) if r.url.endswith("/speak") else None,
    )
    run.with_voice(4.0)
    page.route("**/api/v1/transcribe*", lambda route: route.fulfill(json={"text": "Something said out loud."}))
    page.reload()
    solve(run, MAIN)
    page.wait_for_selector(".session .mic:not([hidden])")
    page.locator(".s-friend .friend").scroll_into_view_if_needed()
    wait_for(page, f"!{MARK}.hidden && Number({MARK}.style.getPropertyValue('--v')) > 0.05")
    lit(run, ".s-friend .friend")
    levels = []
    for _ in range(12):
        levels.append(page.evaluate(f"Number({MARK}.style.getPropertyValue('--v'))"))
        page.wait_for_timeout(120)
    assert max(levels) - min(levels) > 0.1, f"the mark does not follow the voice: {levels}"
    hello = run.line()
    assert until(page, lambda: " ".join(run.spoken) == hello, 20), run.spoken
    # every sentence is asked for at once and takes 4 s to play, longer on a busy computer
    assert until(page, lambda: page.evaluate(f"{MARK}.hidden"), 45), "the mark stays after the voice has ended"
    page.wait_for_timeout(1500)
    react_to_pauses(run, murmured)
    page.context.close()


def react_to_pauses(run: Run, murmured: list[str]) -> None:
    page = run.page
    page.evaluate(f"""() => {{ window.reacted = [];
      new MutationObserver(() => {{ if ({MARK}.dataset.heard) window.reacted.push(Math.round(performance.now() - window.held)); }})
        .observe({MARK}, {{ attributes: true, attributeFilter: ['data-heard'] }}); }}""")

    def hold() -> None:
        page.evaluate("() => { window.held = performance.now(); }")
        page.dispatch_event(".mic", "pointerdown")
        page.wait_for_selector(".mic.recording")

    def release() -> None:
        page.dispatch_event(".mic", "pointerup")
        wait_for(page, "!document.querySelector('.mic').matches('.recording, .working')")

    hold()
    wait_for(page, f"!{MARK}.hidden && {MARK}.dataset.heard === '1'", timeout=6)
    lit(run, ".s-friend .friend")
    wait_for(page, "window.reacted.length >= 2", timeout=12)
    page.wait_for_timeout(1500)
    release()
    reacted = page.evaluate("window.reacted")
    assert len(reacted) == 2 and reacted[1] - reacted[0] >= 5900, f"reactions at {reacted} ms"
    tiny = [text for text in murmured if text in MURMURS]
    assert sorted(tiny) == sorted(MURMURS), f"the tiny sounds are asked for once: {tiny}"
    page.evaluate("import('./reactions.js').then((m) => m.setReactions(false))")
    hold()
    page.wait_for_timeout(3800)
    release()
    assert len(page.evaluate("window.reacted")) == 2, "a reaction with reactions turned off"


def check_calm_mark(run: Run) -> None:
    """Reduced motion: the mark is shown still, and a reaction moves nothing."""
    still = run.page.evaluate("""async () => {
      const { voiceMark } = await import('./reactions.js');
      const { createFriend } = await import('./friend.js');
      const mark = voiceMark(), friend = createFriend('mia');
      document.body.append(friend.el, mark.el);
      mark.level(0.5);
      const speaking = [mark.el.hidden, mark.el.style.getPropertyValue('--v')];
      mark.level(null);
      const reacted = friend.react();
      mark.heard();
      const heard = [mark.el.hidden, getComputedStyle(mark.el.firstChild).animationName, friend.el.querySelectorAll('video').length];
      friend.destroy();
      friend.el.remove();
      mark.el.remove();
      return [speaking, reacted, heard]; }""")
    assert still == [[False, ""], True, [False, "none", 0]], still
