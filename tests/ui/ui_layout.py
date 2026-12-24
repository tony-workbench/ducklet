"""The look of every key screen: no overflow at eight widths, text that can be read against its ground, controls big
enough to touch, and a picture that is compared with its baseline."""

from __future__ import annotations

import base64
import gzip
import re
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ui_code import EXPLAIN, answer_or_jump, run_tests, say_plan, source, start, work_by_hand
from ui_lessons import MAIN
from ui_session import crowd
from uikit import MISSING_SHEETS, ROOT, SETTLED, Place, Run, overlaps, wait_for

if TYPE_CHECKING:
    from playwright.sync_api import Page

WIDTHS = {"phone": (320, 360, 375, 390, 426, 440), "desktop": (768, 900, 1280, 1440)}
ASSETS = ROOT / "src" / "ducklet" / "ui" / "assets"
BASELINE = Path(__file__).parent / "baseline"
BLOCK = 16  # px: a changed colour or a moved part shows in a block, the smoothing of letters does not
BLOCK_CHANGED = 22  # of 255
PICTURED = (375, 426)  # px: a picture is kept at these widths of a phone too, to look at
APART = {  # what never lies over each other, by screen; the parts of a page in sight at the same time
    "home": ".bar, .duo-head, .duo-body",
    "session": ".s-head, .s-thoughts, .s-speech, .s-friend",
    "session-crowded": ".s-head, .s-thoughts, .s-speech, .s-friend",
    "trace": ".trace-code, .trace-stage, .code-side",
    "plan": ".plan-panel, .code-side",
    "write": ".problem-panel, .editor-panel, .tests-panel, .code-side",
    "summary": ".bar, .duo-head, .duo-body",
}
FIRST_SCREEN_KB = 80  # what a first visitor's browser fetches before they can pick a friend, compressed
MOST_CHANGED = 0.02  # the share of blocks that may differ
FIXED_LINE = "So what happens to the total after the first number?"  # the friend's own words change from run to run

OVERFLOW = """() => {
  const wide = document.documentElement.scrollWidth - innerWidth;
  if (wide <= 0) return '';
  const out = [...document.querySelectorAll('body *')].filter((e) => {
    if (e.getBoundingClientRect().right <= innerWidth + 1) return false;
    for (let up = e.parentElement; up !== document.body; up = up.parentElement)  // inside a box that scrolls or cuts
      if (up.getBoundingClientRect().right <= innerWidth + 1 && getComputedStyle(up).overflowX !== 'visible') return false;
    return true; });
  return `${wide} px too wide: ` + out.slice(0, 3).map((e) => e.tagName + '.' + e.className).join(', '); }"""
SMALL = """(least) => [...document.querySelectorAll('button, a[class*=btn], .nav a, select, summary, input, textarea')]
  .filter((e) => e.offsetParent && !e.disabled && !e.closest('[inert]')).flatMap((e) => {
    e.scrollIntoView({ block: 'center', inline: 'nearest' });
    const r = e.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
    if (r.height >= least - 0.5 || r.width === 0 || e.closest('label')?.getBoundingClientRect().height >= least - 0.5) return [];
    const hit = (dy) => { const t = document.elementFromPoint(x, y + dy); return t && (e.contains(t) || t.contains(e) && t.matches('label')); };
    return hit(1 - least / 2) && hit(least / 2 - 1) ? [] : [`${e.tagName}.${e.className} "${e.textContent.slice(0, 20)}" ${Math.round(r.height)} px`]; })"""
TEXTS = """() => {
  const blend = (e) => { let o = 1; for (let n = e; n; n = n.parentElement) o *= Number(getComputedStyle(n).opacity); return o; };
  const out = [], walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) {
    const e = walk.currentNode.parentElement, text = walk.currentNode.textContent.trim();
    if (!text || !e.checkVisibility({ visibilityProperty: true, opacityProperty: true }) || e.closest('option, [disabled], [aria-hidden=true], .sr')) continue;
    const range = document.createRange();
    range.selectNodeContents(walk.currentNode);
    const r = [...range.getClientRects()].find((b) => b.width > 3 && b.height > 3);
    if (!r || r.top < 0 || r.bottom > innerHeight || r.left < 0 || r.right > innerWidth) continue;
    const shown = (y) => { const t = document.elementFromPoint(r.left + r.width / 2, y); return t && (e.contains(t) || t.contains(e)); };
    if (![r.top + r.height / 2, r.bottom - 2].every(shown)) continue;  // behind the box at the foot, wholly or in part
    const s = getComputedStyle(e), size = parseFloat(s.fontSize);
    out.push({ text: text.slice(0, 30), name: e.className || e.tagName, color: s.color, opacity: blend(e),
      large: size >= 24 || (size >= 18.6 && Number(s.fontWeight) >= 700), box: [r.left, r.top, r.width, r.height] });
  }
  return out; }"""
HIDE_TEXT = """(on) => { window.noText ??= new CSSStyleSheet();
  window.noText.replaceSync('*, *::before, *::after { color: transparent !important; caret-color: transparent !important; text-shadow: none !important; text-decoration-color: transparent !important; transition: none !important }');
  document.adoptedStyleSheets = on ? [window.noText] : []; }"""
LUMA = """const linear = (v) => { v /= 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
  const luma = ([r, g, b]) => 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b);
  const pixels = async (src) => { const img = new Image(); img.src = src; await img.decode();
    const c = Object.assign(document.createElement('canvas'), { width: img.width, height: img.height });
    const p = c.getContext('2d', { willReadFrequently: true }); p.drawImage(img, 0, 0); return { c, p, w: img.width, h: img.height }; };"""
CONTRAST = (
    "async ([png, texts]) => {"
    + LUMA
    + """
  const { p, w } = await pixels('data:image/png;base64,' + png);
  return texts.flatMap((t) => {
    const [x, y, width, height] = t.box.map(Math.round);
    const data = p.getImageData(x, y, Math.max(1, Math.min(width, w - x)), Math.max(1, height)).data;
    const found = [];
    for (let i = 0; i < data.length; i += 4 * 7) {
      const ground = [data[i], data[i + 1], data[i + 2]];
      const ink = t.rgb.map((v, n) => v * t.alpha + ground[n] * (1 - t.alpha));
      const [a, b] = [luma(ink), luma(ground)].sort((m, n) => n - m);
      found.push((a + 0.05) / (b + 0.05));
    }
    const low = found.sort((a, b) => a - b)[Math.floor(found.length * 0.05)];
    return low < (t.large ? 3 : 4.5) ? [`${low.toFixed(2)} "${t.text}" (${t.name})`] : []; }); }"""
)
COMPARE = (
    "async ([was, now, block, limit]) => {"
    + LUMA
    + """
  const a = await pixels(was), b = await pixels(now);
  if (a.w !== b.w || a.h !== b.h) return 1;
  const A = a.p.getImageData(0, 0, a.w, a.h).data, B = b.p.getImageData(0, 0, b.w, b.h).data;
  let changed = 0, all = 0;
  for (let y = 0; y + block <= a.h; y += block) for (let x = 0; x + block <= a.w; x += block) {
    const sum = [0, 0, 0];
    for (let j = y; j < y + block; j++) for (let i = x; i < x + block; i++) for (let n = 0; n < 3; n++) {
      const at = (j * a.w + i) * 4 + n; sum[n] += A[at] - B[at]; }
    all += 1;
    if (Math.max(...sum.map(Math.abs)) / (block * block) > limit) changed += 1;
  }
  return changed / all; }"""
)
TO_WEBP = (
    "async (png) => {"
    + LUMA
    + " const { c } = await pixels('data:image/png;base64,' + png); return c.toDataURL('image/webp', 0.72); }"
)


def colour(text: str) -> tuple[list[float], float]:
    """A computed colour as red, green, blue (0 to 255) and alpha."""
    values = [float(v) for v in re.findall(r"-?[\d.]+", text.replace("color(srgb", ""))]
    if text.startswith("color(srgb"):
        values[:3] = [v * 255 for v in values[:3]]
    return values[:3], values[3] if len(values) > 3 else 1.0


class Look:
    """Looks at one state after another; every fault is kept, so one run shows them all."""

    def __init__(self, run: Run, lab: Page, *, update: bool) -> None:
        self.run, self.lab, self.update = run, lab, update  # `lab` is an empty page for work on pixels
        self.faults: list[str] = []

    def at(self, name: str) -> None:
        page, size = self.run.page, self.run.size
        page.evaluate(SETTLED)
        height = page.viewport_size["height"] if page.viewport_size else 800
        usual = 390 if size == "phone" else 1280
        for width in WIDTHS[size]:
            page.set_viewport_size({"width": width, "height": height})
            page.wait_for_timeout(80)
            wide = page.evaluate(OVERFLOW)
            if wide:
                self.faults.append(f"{name} at {width} px: {wide}")
            apart = APART.get(name, ".bar, #view")
            if page.locator(apart).count() < 2:
                self.faults.append(f"{name} at {width} px: nothing to compare for {apart}")
            over = overlaps(page, apart)
            self.faults += [f"{name} at {width} px: {pair}" for pair in over]
            if width in PICTURED:
                page.screenshot(path=str(self.run.out / f"{size}-{name}-{width}.png"), scale="css")
        page.set_viewport_size({"width": usual, "height": height})
        page.wait_for_timeout(120)
        page.evaluate("scrollTo(0, 0)")
        self.read(name)
        self.compare(name)
        least = 44 if size == "phone" else 32  # px, for a finger and for a mouse
        self.faults += [f"{name}: too small to press: {small}" for small in page.evaluate(SMALL, least)]
        page.evaluate("scrollTo(0, 0)")
        self.faults += [f"{name}: a sheet is missing: {rule}" for rule in page.evaluate(MISSING_SHEETS)[:5]]

    def read(self, name: str) -> None:
        """Contrast, measured on the pixels behind the letters: the light on the friend is a gradient."""
        page = self.run.page
        texts: list[dict[str, Any]] = page.evaluate(TEXTS)
        for text in texts:
            text["rgb"], alpha = colour(text.pop("color"))
            text["alpha"] = alpha * text.pop("opacity")
        page.evaluate(HIDE_TEXT, True)
        png = page.screenshot(scale="css")
        page.evaluate(HIDE_TEXT, False)
        faint = self.lab.evaluate(CONTRAST, [base64.b64encode(png).decode(), texts])
        self.faults += [f"{name}: contrast {fault}" for fault in faint]

    def compare(self, name: str) -> None:
        """Against tests/ui/baseline/, so that a change of look nobody meant is seen."""
        page = self.run.page
        page.evaluate(
            "(t) => document.querySelectorAll('.speech-text, .ask-line').forEach((e) => { e.textContent = t; })",
            FIXED_LINE,
        )
        now = self.lab.evaluate(TO_WEBP, base64.b64encode(page.screenshot(scale="css")).decode())
        data = base64.b64decode(now.split(",", 1)[1])
        path = BASELINE / f"{self.run.size}-{name}.webp"
        (self.run.out / path.name).write_bytes(data)
        if self.update or not path.is_file():
            if not self.update:
                self.faults.append(f"{name}: no baseline; run with --update-baseline")
                return
            BASELINE.mkdir(exist_ok=True)
            path.write_bytes(data)
            return
        was = "data:image/webp;base64," + base64.b64encode(path.read_bytes()).decode()
        share = self.lab.evaluate(COMPARE, [was, now, BLOCK, BLOCK_CHANGED])
        if share > MOST_CHANGED:
            self.faults.append(f"{name}: {share:.1%} of the picture changed; compare {path.name} with the one in --out")


def walk_code(run: Run, at: Callable[[str], None]) -> None:
    page = run.page
    start(run, MAIN)
    at("understand")
    work_by_hand(run, MAIN)
    at("plan")
    say_plan(run)
    at("write")
    run_tests(run, source(MAIN).split("\n", 1)[0] + "\n    return None\n", "fail")
    at("tests-fail")
    run_tests(run, source(MAIN), "pass")
    at("tests-pass")
    page.click("text=Trace it step by step")
    page.wait_for_selector(".trace-view .code-line")
    at("trace")
    for _ in range(40):
        if page.locator(EXPLAIN).count():
            break
        answer_or_jump(page)
    page.click(EXPLAIN)
    page.wait_for_selector(".session .speech-text")


def walk(run: Run, at: Callable[[str], None]) -> None:
    """Through every key screen, in the order a learner meets them."""
    page = run.page
    run.go("pick")
    page.wait_for_selector(".pick-one")
    wait_for(page, "document.querySelectorAll('.friend-img.on').length === 5")
    page.click(".pick-one[data-friend=mia]")
    at("pick")
    page.click(".pick-go .study")
    page.wait_for_selector(".home .lesson-go")
    at("home")
    for screen, ready in (
        ("skills", "main h1"),
        ("cards", "main h1"),
        ("results", ".learned"),
        ("settings", "#provider"),
        ("add", ".add-code"),
    ):
        run.go(screen)
        page.wait_for_selector(ready)
        at(screen)
    walk_code(run, at)
    at("session")
    page.route("**/api/v1/sessions/s-*", lambda route: route.fulfill(json=crowd(route.fetch().json())), times=1)
    page.reload()
    page.wait_for_selector(".session .speech-text")
    at("session-crowded")
    page.reload()
    page.wait_for_selector(".session .speech-text")
    run.finish()
    at("summary")
    run.go("cards")
    page.reload()
    page.click("text=Practise now")
    page.wait_for_selector(".card-front")
    at("card")


def check_look(place: Place, *, update: bool) -> None:
    lab = place.browser.new_page()
    run = place.run("look", reduced_motion="reduce")
    look = Look(run, lab, update=update)
    try:
        walk(run, look.at)
        assert not page_motion(run.page), "something moves with reduced motion"
    finally:
        place.problems += [f"{place.size}: {fault}" for fault in look.faults]
        run.page.context.close()
        lab.close()


def page_motion(page: Page) -> list[str]:
    return page.evaluate(
        "document.getAnimations().filter((a) => a.playState === 'running' && a.effect.getTiming().iterations === Infinity).map((a) => a.animationName)"
    )


# --- how the page arrives ----------------------------------------------------------------------------------------

IN_APP = {
    "ios": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148",
    "android": "Mozilla/5.0 (Linux; Android 15; Pixel 9; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/131.0 Mobile Safari/537.36",
}
SHIFTS = """window.shifts = 0; new PerformanceObserver((list) => list.getEntries()
  .forEach((e) => { if (!e.hadRecentInput) window.shifts += e.value; })).observe({ type: 'layout-shift', buffered: true });"""


def check_slow_network(place: Place) -> None:
    """Every file comes late, the font last: something is on show meanwhile, and nothing jumps when they arrive."""
    run = place.run("slow", SHIFTS if place.engine == "chromium" else "window.shifts = 0;")
    page = run.page

    def late(route: Any) -> None:
        page.wait_for_timeout(900 if ".woff2" in route.request.url else 250)
        route.continue_()

    page.route(re.compile(r"\.(js|css|woff2|webp)(\?|$)|/api/v1/"), late)
    run.go("home")
    page.reload(wait_until="commit")
    page.wait_for_selector(".home .lesson-go", timeout=60_000)
    page.wait_for_load_state("networkidle")
    page.evaluate("document.fonts.ready.then(() => true)")
    page.wait_for_timeout(500)
    moved = page.evaluate("window.shifts")
    page.unroute_all(behavior="ignoreErrors")
    assert moved <= 0.1, f"the home page jumps while it loads: {moved:.3f}"
    run.shot("home")
    page.context.close()


def check_first_screen(place: Place) -> None:
    """How much a first visitor's browser fetches until the five friends stand there. Text counts as gzip sends it,
    a picture or a font as it is."""
    run = place.run("weight")
    page, weights = run.page, {}
    run.go("pick")
    page.wait_for_selector(".pick-one")
    address = page.url
    page.goto("about:blank")  # so that a late answer to this first visit is not counted for the next one
    page.on("response", lambda r: weights.setdefault(r.url.rsplit("/", 1)[-1].split("?")[0] or "index.html", r))
    page.goto(address)
    wait_for(page, "document.querySelectorAll('.friend-img.on').length === 5")
    page.wait_for_load_state("networkidle")
    sizes = {}
    for name, response in weights.items():
        body = response.body()
        packed = name.endswith((".webp", ".png", ".woff2"))
        sizes[name] = len(body) if packed else len(gzip.compress(body, 9))
    sizes["icon.png"] = (ASSETS / "icon.png").stat().st_size  # only a browser with a window asks for it
    total = sum(sizes.values()) / 1024
    largest = ", ".join(f"{n} {b / 1024:.1f}" for n, b in sorted(sizes.items(), key=lambda x: -x[1])[:6])
    print(f"{place.size} first screen: {total:.1f} KB of {FIRST_SCREEN_KB} in {len(sizes)} files ({largest})")
    page.context.close()
    assert total <= FIRST_SCREEN_KB, f"the first screen weighs {total:.1f} KB: {largest}"


HOVERED = """(q) => { const s = getComputedStyle(document.querySelector(q)); return [s.color, s.borderColor, s.backgroundColor]; }"""


def check_hover(run: Run) -> None:
    """What can be pressed answers the pointer: a main button, a second button, a row, a tab, a hint."""
    page = run.page
    run.go("home")
    page.wait_for_selector(".home .lesson-go")
    for query in (".next-go", ".home-links [class*=-secondary]", ".path .lesson-go", ".nav a[data-nav=cards]"):
        page.mouse.move(0, 0)
        page.wait_for_timeout(250)
        before = page.evaluate(HOVERED, query)
        page.hover(query)
        page.wait_for_timeout(250)
        assert page.evaluate(HOVERED, query) != before, f"{query} does not answer the pointer"


def check_in_app(place: Place) -> None:
    """Inside another app's browser: no storage, a missing microphone, a page that is still whole."""
    blocked = """Object.defineProperty(window, 'localStorage', { get() { throw new DOMException('no', 'SecurityError'); } });
      Object.defineProperty(navigator, 'mediaDevices', { value: undefined });"""
    for name, agent in IN_APP.items():
        run = place.run(f"in-app-{name}", blocked, user_agent=agent)
        for screen, ready in (("home", ".home .lesson-go"), ("settings", "#provider"), ("results", ".learned")):
            run.go(screen)
            run.page.wait_for_selector(ready)
            run.shot(screen)
        run.page.context.close()


def check_dragging(run: Run) -> None:
    """The friend and the buttons cannot be dragged or marked by accident; what the learner reads can be marked."""
    run.go("home")
    run.page.wait_for_selector(".home .lesson-go")
    found = run.page.evaluate("""() => { const of = (q) => getComputedStyle(document.querySelector(q)).userSelect;
      return [[...document.querySelectorAll('.friend img')].every((i) => i.draggable === false), of('button'), of('.duo-head h1')]; }""")
    assert found[0] and found[1] == "none" and found[2] != "none", found
