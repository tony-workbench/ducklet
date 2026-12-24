"""Small faults of the layout that a picture of the whole screen lets through: something just below the window, behind a
box, cut off, or a few pixels to one side."""

from __future__ import annotations

from collections.abc import Iterator
from typing import TYPE_CHECKING

from uikit import Run, wait_for

if TYPE_CHECKING:
    from playwright.sync_api import Page

ON_ARROWS = """() => { const svg = document.querySelector('.tr-arrows'); 
  svg.querySelectorAll('path').forEach((p) => { p.style.pointerEvents = 'stroke'; });
  const hidden = [...svg.querySelectorAll('path')].filter((p) => { p.scrollIntoView({ block: 'center' });
    const at = p.getPointAtLength(4).matrixTransform(p.getScreenCTM()), seen = document.elementFromPoint(at.x, at.y);
    return !seen?.closest('.tr-arrows'); });
  svg.querySelectorAll('path').forEach((p) => p.removeAttribute('style'));
  return [svg.querySelectorAll('path').length, hidden.length]; }"""
CUT_PLACEHOLDERS = """() => [...document.querySelectorAll('textarea')].filter((e) => e.offsetParent && !e.value).filter((e) => {
  e.value = e.placeholder; const cut = e.scrollHeight > e.clientHeight + 1; e.value = ''; return cut; }).map((e) => e.placeholder)"""
# On a phone, at any step: how much of the friend's newest words the box at the foot, the line on top or the window's
# edge covers, in pixels.
COVERED = """() => {
  const line = document.querySelector('.s-speech .speech-text, .code-side .speech-text');
  const box = line?.getBoundingClientRect();
  if (innerWidth > 820 || !line?.textContent.trim() || !box.height) return 0;
  const edge = (selector, side) => [...document.querySelectorAll(selector)]
    .filter((e) => /sticky|fixed/.test(getComputedStyle(e).position)).map((e) => e.getBoundingClientRect()[side]);
  const foot = Math.min(innerHeight, ...edge('.s-panel, .side-slot, .demo-banner', 'top'));
  const top = Math.max(0, ...edge('.status-line', 'bottom'));
  return Math.round(Math.max(box.bottom - foot, top - box.top, 0));
}"""
BROKEN_VALUES = r"""() => [...document.querySelectorAll('.test-io dd')].filter((e) => e.offsetParent).flatMap((dd) => {
  const walk = document.createTreeWalker(dd, NodeFilter.SHOW_TEXT), r = document.createRange(), letters = [];
  while (walk.nextNode()) for (let i = 0; i < walk.currentNode.length; i++) {
    r.setStart(walk.currentNode, i); r.setEnd(walk.currentNode, i + 1);
    letters.push([walk.currentNode.data[i], Math.round(r.getBoundingClientRect().top)]); }
  return letters.slice(1).flatMap(([now, top], i) => letters[i][1] < top - 4 && !/[\s([{,]/.test(letters[i][0]) && !/\s/.test(now)
    ? [`${dd.textContent}: ${letters[i][0]}|${now}`] : []); })"""


def answer_in_sight(run: Run) -> None:
    """The box and Send are in the window without scrolling, and the friend's line is not behind them."""
    page = run.page
    wait_for(
        page,
        "!document.getAnimations().some((a) => a.effect.getComputedTiming().iterations === 1 && a.playState === 'running')",
    )
    height = page.evaluate("innerHeight")
    tops = page.evaluate(
        "['.speech', '.say-box', '.say .send'].map((q) => { const r = document.querySelector(q).getBoundingClientRect(); return [r.top, r.bottom]; })"
    )
    speech, box, send = tops
    assert max(box[1], send[1]) <= height, f"the answer is below the window: {box} {send} of {height}"
    if run.size == "phone":
        assert speech[1] <= box[0], f"the friend's line is behind the box: {speech} {box}"


def words_in_sight(run: Run, where: str) -> None:
    """What the friend just said is above the box to answer in, however tall the box has become."""
    run.page.wait_for_timeout(500)
    covered = run.page.evaluate(COVERED)
    if covered > 1:
        run.shot("words-covered")
    assert covered <= 1, f"{covered} px of the friend's words are out of sight {where}"


def hints_outside(page: Page) -> list[str]:
    """What of the stage's hints, each one opened, and of the words under a bead lies outside the window."""
    return page.evaluate("""() => {
      const out = (e) => { const r = e.getBoundingClientRect();
        return !r.width || r.left < 0 || r.right > innerWidth ? [`${e.className} ${Math.round(r.left)} to ${Math.round(r.right)}`] : []; };
      const tags = [...document.querySelectorAll('.stage .bead-tag')].flatMap(out);
      const tips = [...document.querySelectorAll('.stage .tip-wrap')].filter((w) => w.offsetParent).flatMap((w) => {
        w.firstElementChild.focus({ preventScroll: true }); return out(w.querySelector('.tip')); });
      document.activeElement.blur();
      return [...tags, ...tips, ...(document.documentElement.scrollWidth > innerWidth + 1 ? ['the page is too wide'] : [])]; }""")


def words_stay_when_the_box_grows(run: Run) -> None:
    """The box grows, the page follows, and in that same moment the box grows again: nobody scrolled the words away."""
    run.page.evaluate("""() => {
      const box = document.querySelector('.code-side .say-box');
      addEventListener('scroll', () => { box.style.height = '160px'; }, { once: true, capture: true });
      box.style.height = '90px'; }""")
    words_in_sight(run, "after the box grew twice")
    run.page.evaluate("document.querySelector('.code-side .say-box').style.height = ''")


def arrows_and_names(page: Page) -> None:
    """In the trace every arrow is drawn over the boxes from its dot on, and each name has a colour of its own."""
    arrows, hidden = page.evaluate(ON_ARROWS)
    assert arrows and not hidden, f"{hidden} of {arrows} arrows are behind a box"
    names = page.evaluate(
        "[...document.querySelectorAll('.tr-frames [data-colour] > .tr-name')].map((e) => [e.parentElement.dataset.colour, getComputedStyle(e).color])"
    )
    assert len(names) > 1 and len({c for _, c in names}) == len({n for n, _ in names}), names


def at_widths(run: Run, narrow: int) -> Iterator[int]:
    """The usual width, and on the phone a narrow one as well."""
    size = run.page.viewport_size
    assert size
    for width in (size["width"], narrow) if run.size == "phone" else (size["width"],):
        run.page.set_viewport_size({"width": width, "height": size["height"]})
        run.page.wait_for_timeout(200)
        yield width
    run.page.set_viewport_size(size)


def nothing_cut(run: Run) -> None:
    for width in at_widths(run, 320):
        cut = run.page.evaluate(CUT_PLACEHOLDERS)
        assert not cut, f"at {width} px cut in half: {cut}"


def whole_values(run: Run) -> None:
    """Code that is too long for its line goes on after a space, a bracket or a comma, on a narrow phone too."""
    for width in at_widths(run, 360):
        broken = run.page.evaluate(BROKEN_VALUES)
        assert not broken, f"at {width} px code breaks inside a value: {broken}"


def strip_whole(page: Page) -> None:
    """All five steps are in sight at the usual widths."""
    left, wide, room = page.evaluate(
        "(() => { const s = document.querySelector('.code-step').parentElement; return [s.scrollLeft, s.scrollWidth, s.clientWidth]; })()"
    )
    assert left == 0 and wide <= room + 1, f"the steps are cut: scrolled {left}, {wide} px in {room} px"


def drawer_details(page: Page) -> None:
    """The cross is in the middle of its button, and the hint of a flag is whole and beside the friend's name."""
    wide = page.evaluate(
        "(() => { const l = document.querySelector('.log'); return l.scrollWidth - l.clientWidth; })()"
    )
    assert wide <= 0, f"the drawer scrolls {wide} px to the side"
    button = page.locator(".drawer .close")
    assert button.inner_text().strip() == "", "a second cross beside the drawn one"
    mark = button.evaluate(
        "(b) => { const s = getComputedStyle(b), m = getComputedStyle(b, '::before'); return [s.display, s.justifyContent, s.alignItems, m.content]; }"
    )
    assert mark[1] == "center" and mark[2] == "center" and mark[3] != "none", mark
    flags = page.locator(".drawer .log-who .flag")
    if not flags.count():
        return
    flags.last.scroll_into_view_if_needed()
    flags.last.focus()
    tip, name, box = page.evaluate(
        """() => { const w = [...document.querySelectorAll('.drawer .log-who .tip-wrap')].at(-1), who = w.closest('.log-who');
        const r = document.createRange(); r.selectNodeContents([...who.childNodes].find((n) => n.textContent.trim()));
        return [w.querySelector('[role=tooltip], .tip'), r, document.querySelector('.drawer')].map((e) => { const b = e.getBoundingClientRect();
          return [b.left, b.right, b.top, b.bottom]; }); }"""
    )
    assert tip[0] >= box[0] and tip[1] <= box[1], f"the hint is cut: {tip} in {box}"
    assert tip[0] >= name[1] or tip[2] >= name[3] or tip[3] <= name[2], f"the hint covers the name: {tip} {name}"


def names_in_a_line(page: Page) -> None:
    """A card that is only a name takes one low line, after the cards with a question."""
    rows = page.evaluate(
        "[...document.querySelectorAll('.made-list li')].map((li) => [!!li.querySelector('.made-front'), li.offsetHeight])"
    )
    assert rows and [asks for asks, _ in rows] == sorted((asks for asks, _ in rows), reverse=True), rows
    assert all(height <= 44 for asks, height in rows if not asks), rows


def in_line_with_title(page: Page) -> None:
    left = page.evaluate(
        "['.kicker .link', 'main h1'].map((q) => { const r = document.createRange(); r.selectNodeContents(document.querySelector(q)); return r.getBoundingClientRect().left; })"
    )
    assert abs(left[0] - left[1]) <= 1.5, f"the link above the title starts at {left[0]}, the title at {left[1]}"
